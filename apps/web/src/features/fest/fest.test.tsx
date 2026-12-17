import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { API_BASE_URL } from "@/lib/env";
import { makeEvent, makePass, vendors } from "@/test/m3";
import { CSRF, db, makeMe, problem, server } from "@/test/msw";
import { renderApp } from "@/test/render";
import { scenesPollInterval } from "./domain";
import { FestPage } from "./FestPage";
import { FoodCourtPage } from "./foodcourt/FoodCourtPage";
import { PassPage } from "./PassPage";

const A = (p: string) => `${API_BASE_URL}/${p}`;
const csrf = http.get(A("auth/csrf"), () => HttpResponse.json({ csrf_token: CSRF }));

describe("FestPage", () => {
  beforeEach(() => {
    db.me = makeMe();
  });

  it("shows the schedule, registers once and offers the pass", async () => {
    let posts = 0;
    server.use(
      csrf,
      http.get(A("fest/events/trinity-2027"), () => HttpResponse.json(makeEvent())),
      http.post(A("fest/events/trinity-2027/pass"), () => {
        posts += 1;
        return HttpResponse.json(makePass(), { status: 201 });
      }),
    );
    renderApp(<FestPage />);
    expect(await screen.findByText("Opening ceremony (demo)")).toBeInTheDocument();
    expect(screen.getByText("Needs Swiggy integration")).toBeInTheDocument();
    expect(screen.queryByText("Gate scanner")).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Register for a free pass" }));
    expect(await screen.findByRole("link", { name: "View your QR pass" })).toBeInTheDocument();
    expect(posts).toBe(1);
  });

  it("offers a retry when the event fails to load", async () => {
    let calls = 0;
    server.use(
      http.get(A("fest/events/trinity-2027"), () =>
        ++calls === 1 ? problem("event-not-found", 404) : HttpResponse.json(makeEvent()),
      ),
    );
    renderApp(<FestPage />);
    await userEvent.click(await screen.findByRole("button", { name: "Try again" }));
    expect(await screen.findByText("Trinity 2027")).toBeInTheDocument();
  });
});

describe("PassPage", () => {
  it("draws the QR and the typed code", async () => {
    server.use(http.get(A("fest/passes/me"), () => HttpResponse.json({ passes: [makePass()] })));
    renderApp(<PassPage />);
    expect(await screen.findByTitle("Your fest pass QR code")).toBeInTheDocument();
    expect(screen.getByTestId("short-code")).toHaveTextContent("ABCD-2345");
  });

  it("has an empty state", async () => {
    server.use(http.get(A("fest/passes/me"), () => HttpResponse.json({ passes: [] })));
    renderApp(<PassPage />);
    expect(await screen.findByText("No pass yet")).toBeInTheDocument();
  });
});

describe("FoodCourtPage", () => {
  it("reviews, sends once with an idempotency key, and never shows a Swiggy badge", async () => {
    const sent: { key: string | null; body: unknown }[] = [];
    server.use(
      csrf,
      http.get(A("fest/vendors"), () => HttpResponse.json(vendors)),
      http.get(A("fest/preorders/me"), () => HttpResponse.json({ preorders: [] })),
      http.post(A("fest/preorders"), async ({ request }) => {
        sent.push({ key: request.headers.get("Idempotency-Key"), body: await request.json() });
        return problem("slot-full", 409);
      }),
    );
    renderApp(<FoodCourtPage />);
    await userEvent.click(await screen.findByRole("button", { name: "Add Masala dosa" }));
    await userEvent.selectOptions(screen.getByLabelText("Pickup slot"), "sl1");
    await userEvent.click(screen.getByRole("button", { name: /Review pre-order/ }));
    await userEvent.click(screen.getByRole("button", { name: "Place pre-order" }));
    expect(await screen.findByText(/That slot is full/)).toBeInTheDocument();
    expect(sent).toHaveLength(1);
    expect(sent[0]!.key).toBeTruthy();
    expect(sent[0]!.body).toEqual({
      vendor_id: "v1",
      slot_id: "sl1",
      lines: [{ item_id: "i1", quantity: 1 }],
    });
    expect(screen.queryByTestId("powered-by-swiggy")).not.toBeInTheDocument();
  });
});

describe("scenesPollInterval", () => {
  const payment = {
    state: "pending" as const,
    bridge_url: null,
    upi_qr_value: null,
    deadline_at: null,
    message: "",
  };
  it("follows the server, never under 5 s, and stops on null", () => {
    expect(scenesPollInterval({ ...payment, next_poll_after_ms: 1000 })).toBe(5000);
    expect(scenesPollInterval({ ...payment, next_poll_after_ms: 8000 })).toBe(8000);
    expect(scenesPollInterval({ ...payment, next_poll_after_ms: null })).toBe(false);
  });
});
