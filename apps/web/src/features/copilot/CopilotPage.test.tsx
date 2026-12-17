import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import type { PlanItemOut, PlanOut } from "@/lib/api";
import { API_BASE_URL } from "@/lib/env";
import { db, makeMe, problem, server } from "@/test/msw";
import { renderApp } from "@/test/render";
import { CopilotPage } from "./CopilotPage";
import { budgetToPaise, parseCuisines } from "./domain";

const A = (p: string) => `${API_BASE_URL}/${p}`;
const PRICE_NOTE = "Item prices from Swiggy menus. Delivery fees and taxes are added at checkout.";

const item = (over: Partial<PlanItemOut> = {}): PlanItemOut => ({
  id: "10000000-0000-4000-8000-000000000001",
  day: 0,
  date: "2026-12-21",
  slot: "lunch",
  restaurant: { id: "r1", name: "Fictional Thalis" },
  menu_item_id: "m1",
  name: "Jain thali",
  price_paise: 15000,
  is_veg: true,
  diet_labels: ["veg", "likely_jain", "protein_rich"],
  price_fetched_at: "2026-12-17T06:30:00Z",
  scheduled_room_code: null,
  can_schedule: true,
  ...over,
});

const plan = (over: Partial<PlanOut> = {}, lunch: PlanItemOut = item()): PlanOut => ({
  id: "20000000-0000-4000-8000-000000000001",
  week_start: "2026-12-21",
  status: "active",
  mode: "ai",
  budget_paise: 120000,
  total_paise: 15000,
  remaining_paise: 105000,
  constraints: {
    diet: ["jain"],
    lunch_days: [0],
    dinner_days: [],
    cuisines_like: [],
    cuisines_avoid: [],
  },
  days: [{ day: 0, date: "2026-12-21", slots: [{ slot: "lunch", item: lunch }] }],
  explanation: "One Jain lunch within your budget.",
  explanation_source: "llm",
  spend: { planned_paise: 15000, ordered_paise: 4200 },
  notes: { price: PRICE_NOTE, diet: "Diet labels are estimates. Confirm with the restaurant." },
  generated_at: "2026-12-17T06:30:00Z",
  turns_left_today: 29,
  powered_by_swiggy: true,
  ...over,
});

const addresses = (list = true) =>
  http.get(A("swiggy/addresses"), () =>
    HttpResponse.json({
      addresses: list
        ? [{ id: "a1", label: "College", summary: "Gate 1", near_campus: true, is_default: true }]
        : [],
      campus_hint: "Pick your campus address.",
      has_more: false,
    }),
  );

function start(current: PlanOut | null, ...extra: Parameters<typeof server.use>) {
  db.me = makeMe({ swiggy_connected: true, diet_preferences: ["jain"] });
  server.use(
    ...extra,
    http.get(A("copilot/plans/current"), () => HttpResponse.json({ plan: current })),
    addresses(),
  );
  return renderApp(<CopilotPage />);
}

async function fillAndSubmit(user: ReturnType<typeof userEvent.setup>) {
  await user.type(await screen.findByLabelText("Weekly budget (₹)"), "1,200");
  await user.click(await screen.findByRole("radio", { name: /College/ }));
  await user.click(screen.getByRole("button", { name: "Build my week" }));
}

describe("budget and cuisine parsing", () => {
  it("converts rupees to paise exactly and rejects bad input", () => {
    expect(budgetToPaise("1,200")).toBe(120000);
    expect(budgetToPaise("1200.5")).toBe(120050);
    for (const bad of ["", "99", "20001", "1.234", "abc", "-500"])
      expect(budgetToPaise(bad)).toBeNull();
  });
  it("splits cuisines", () => {
    expect(parseCuisines("south indian, chaat")).toEqual(["south indian", "chaat"]);
    expect(parseCuisines("pizza!")).toBeNull();
  });
});

describe("Copilot page", () => {
  it("shows a skeleton, then an error with retry", async () => {
    let fail = true;
    db.me = makeMe({ swiggy_connected: true });
    server.use(
      http.get(A("copilot/plans/current"), () =>
        fail ? problem("internal-error", 500) : HttpResponse.json({ plan: null }),
      ),
      addresses(),
    );
    renderApp(<CopilotPage />);
    expect(screen.getByRole("status", { name: "Loading your plan" })).toBeInTheDocument();
    const retry = await screen.findByRole("button", { name: "Try again" });
    fail = false;
    await userEvent.click(retry);
    expect(await screen.findByText(/No plan yet/)).toBeInTheDocument();
  });

  it("says the feature is unavailable on 404", async () => {
    start(
      null,
      http.get(A("copilot/plans/current"), () => problem("not-found", 404)),
    );
    expect(await screen.findByText("Copilot is not available")).toBeInTheDocument();
  });

  it("asks to connect Swiggy and hides the form", async () => {
    start(null);
    db.me = makeMe({ swiggy_connected: false });
    expect(await screen.findByText("Connect Swiggy to plan")).toBeInTheDocument();
    expect(screen.queryByRole("form", { name: "Plan your week" })).not.toBeInTheDocument();
  });

  it("handles no saved address", async () => {
    db.me = makeMe({ swiggy_connected: true });
    server.use(
      http.get(A("copilot/plans/current"), () => HttpResponse.json({ plan: null })),
      addresses(false),
    );
    renderApp(<CopilotPage />);
    expect(await screen.findByText("No saved Swiggy addresses")).toBeInTheDocument();
  });

  it("sends paise and renders the plan with disclaimers and the badge", async () => {
    let body: Record<string, unknown> = {};
    const user = userEvent.setup();
    start(
      null,
      http.post(A("copilot/plan"), async ({ request }) => {
        body = (await request.json()) as Record<string, unknown>;
        return HttpResponse.json(plan({ mode: "fallback" }), { status: 201 });
      }),
    );
    await fillAndSubmit(user);
    const week = await screen.findByRole("region", { name: "Your week" });
    expect(body).toMatchObject({
      budget_paise: 120000,
      diet: ["jain"],
      lunch_days: [0, 1, 2, 3, 4],
      dinner_days: [],
      lunch_address_id: "a1",
    });
    expect(within(week).getByTestId("powered-by-swiggy")).toBeInTheDocument();
    expect(within(week).getByText(PRICE_NOTE)).toBeInTheDocument();
    expect(
      within(week).getByText("Likely Jain-friendly · confirm with restaurant"),
    ).toBeInTheDocument();
    expect(within(week).getByText("Protein-rich (estimate)")).toBeInTheDocument();
    expect(within(week).getByText(/built without it/)).toBeInTheDocument();
    expect(within(week).getByTestId("spend-meter")).toHaveTextContent("₹42");
    expect(week.textContent).not.toMatch(/calorie|kcal|grams/i);
  });

  it.each([
    [
      "budget-infeasible",
      422,
      { min_budget_paise: 150000 },
      /cheapest matching week needs at least/,
    ],
    ["no-candidates", 422, {}, /No open restaurant/],
    ["swiggy-reauth-required", 409, {}, /connection expired/],
  ])("explains %s", async (slug, status, extra, text) => {
    const user = userEvent.setup();
    start(
      null,
      http.post(A("copilot/plan"), () => problem(slug, status, extra as object)),
    );
    await fillAndSubmit(user);
    expect(await screen.findByText(text)).toBeInTheDocument();
  });

  it("stops at the turn limit", async () => {
    start(plan({ turns_left_today: 0 }));
    expect(await screen.findByText(/used today's Copilot turns/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Swap Monday lunch" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
  });

  it("swaps a meal, and reports when there is no alternative", async () => {
    const user = userEvent.setup();
    let calls = 0;
    start(
      plan(),
      http.post(A("copilot/plans/:plan/items/:item/swap"), () =>
        ++calls === 1
          ? HttpResponse.json(plan({}, item({ menu_item_id: "m2", name: "Jain dosa" })))
          : problem("swap-no-alternative", 409),
      ),
    );
    await user.click(await screen.findByRole("button", { name: "Swap Monday lunch" }));
    expect(await screen.findByText("Jain dosa")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Swap Monday lunch" }));
    expect(await screen.findByText(/No other item keeps your plan/)).toBeInTheDocument();
  });

  it("asks for the cart acknowledgement before creating a room", async () => {
    const user = userEvent.setup();
    const sent: { body: Record<string, unknown>; key: string | null }[] = [];
    start(
      plan(),
      http.post(A("copilot/plans/:plan/schedule-lunch"), async ({ request }) => {
        const body = (await request.json()) as Record<string, unknown>;
        sent.push({ body, key: request.headers.get("Idempotency-Key") });
        if (!body.replace_swiggy_cart_ack) return problem("cart-replace-ack-required", 422);
        return HttpResponse.json(
          {
            room_code: "7K3QMD",
            created: true,
            drop: {},
            item: item({ scheduled_room_code: "7K3QMD", can_schedule: false }),
            message: "Added.",
          },
          { status: 201 },
        );
      }),
    );
    await user.click(await screen.findByRole("button", { name: "Add Monday lunch to my drop" }));
    await user.click(screen.getByRole("button", { name: "Add to drop" }));
    const create = await screen.findByRole("button", { name: "Create room and add" });
    expect(create).toBeDisabled();
    await user.click(screen.getByRole("checkbox", { name: /I understand/ }));
    await user.click(create);
    expect(await screen.findByRole("link", { name: "Open room 7K3QMD" })).toHaveAttribute(
      "href",
      "/r/7K3QMD",
    );
    expect(sent[0]!.body.replace_swiggy_cart_ack).toBeUndefined();
    expect(sent[1]!.body.replace_swiggy_cart_ack).toBe(true);
    expect(sent[0]!.key).toBeTruthy();
    expect(sent[1]!.key).not.toBe(sent[0]!.key);
  });

  it("shows chat replies and falls back to the form when the assistant is down", async () => {
    const user = userEvent.setup();
    let up = true;
    start(
      plan(),
      http.post(A("copilot/chat"), () =>
        up
          ? HttpResponse.json({
              reply: "Which day?",
              action: "clarify",
              plan: null,
              turns_left_today: 28,
            })
          : problem("copilot-unavailable", 503, { fallback: "use_form" } as object),
      ),
    );
    await user.type(await screen.findByLabelText("Message"), "cheaper please");
    await user.click(screen.getByRole("button", { name: "Send" }));
    expect(await screen.findByText("Which day?")).toBeInTheDocument();
    expect(screen.getByText("28 Copilot turns left today.")).toBeInTheDocument();
    up = false;
    await user.type(screen.getByLabelText("Message"), "again");
    await user.click(screen.getByRole("button", { name: "Send" }));
    await user.click(await screen.findByRole("button", { name: "Use the form" }));
    expect(screen.getByRole("form", { name: "Plan your week" })).toBeInTheDocument();
  });
});
