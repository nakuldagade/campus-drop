import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { API_BASE_URL } from "@/lib/env";
import { makeDrop } from "@/test/m1";
import { CSRF, db, makeMe, problem, server } from "@/test/msw";
import { renderApp } from "@/test/render";
import { MarshalPage } from "./MarshalPage";

const queue = {
  drop: makeDrop(),
  generated_at: "2026-12-16T07:00:00Z",
  orders: [
    {
      order_id: "o1",
      short_ref: "ABCD",
      host_first_name: "Asha",
      member_count: 3,
      item_count: 5,
      room_status: "AT_POINT",
      eta_text: null,
      placed_at: "2026-12-16T06:05:00Z",
      handed_over_at: null,
    },
  ],
  counts: { placed: 0, at_point: 1, handed_over: 0 },
  batching: { available: false, label: "Requires Swiggy dispatch integration" },
};
const tap = async (digits: string) => {
  for (const d of digits) await userEvent.click(screen.getByRole("button", { name: d }));
};

describe("MarshalPage", () => {
  it("is for marshals only", async () => {
    db.me = makeMe({ roles: [] });
    renderApp(<MarshalPage />);
    expect(await screen.findByText("Marshals only")).toBeInTheDocument();
  });

  it("shows the queue, takes 4 digits and hands over", async () => {
    db.me = makeMe({ roles: ["marshal"] });
    let body: unknown;
    server.use(
      http.get(`${API_BASE_URL}/auth/csrf`, () => HttpResponse.json({ csrf_token: CSRF })),
      http.get(`${API_BASE_URL}/marshal/queue`, () => HttpResponse.json(queue)),
      http.post(`${API_BASE_URL}/marshal/handover`, async ({ request }) => {
        body = await request.json();
        return HttpResponse.json({
          order_id: "o1",
          short_ref: "ABCD",
          host_first_name: "Asha",
          item_count: 5,
          handed_over_at: "2026-12-16T07:20:00Z",
        });
      }),
    );
    renderApp(<MarshalPage />);
    expect(await screen.findByTestId("queue-row")).toHaveTextContent("ABCD · Asha");
    expect(screen.getByTestId("needs-swiggy")).toBeInTheDocument();
    const go = screen.getByRole("button", { name: "Hand over" });
    await waitFor(() => expect(go).toBeDisabled());
    await tap("47");
    expect(go).toBeDisabled();
    await tap("29");
    expect(screen.getByTestId("pad-display")).toHaveTextContent("4729");
    await tap("1"); // a fifth digit is ignored
    expect(screen.getByTestId("pad-display")).toHaveTextContent("4729");
    await userEvent.click(go);
    expect(await screen.findByTestId("handover-ok")).toHaveTextContent("Asha");
    expect(body).toEqual({ kind: "drop_order", drop_id: queue.drop.id, code: "4729" });
    expect(screen.getByTestId("pad-display")).toHaveTextContent("••••"); // cleared
  });

  it("explains wrong codes with attempts left and the lock-out", async () => {
    db.me = makeMe({ roles: ["admin"] });
    let n = 0;
    server.use(
      http.get(`${API_BASE_URL}/auth/csrf`, () => HttpResponse.json({ csrf_token: CSRF })),
      http.get(`${API_BASE_URL}/marshal/queue`, () => HttpResponse.json(queue)),
      http.post(`${API_BASE_URL}/marshal/handover`, () => {
        n += 1;
        return n === 1
          ? problem("pickup-code-invalid", 400, { attempts_remaining: 9 } as never)
          : problem("pickup-attempts-exceeded", 429, { retry_after_seconds: 600 });
      }),
    );
    renderApp(<MarshalPage />);
    await screen.findByTestId("queue-row");
    await waitFor(() => expect(screen.getByRole("button", { name: "Hand over" })).toBeDisabled());
    await tap("1111");
    await userEvent.click(screen.getByRole("button", { name: "Hand over" }));
    expect(await screen.findByText(/9 attempts left/)).toBeInTheDocument();
    await tap("2222");
    await userEvent.click(screen.getByRole("button", { name: "Hand over" }));
    expect(
      await screen.findByText(/Too many wrong codes. Try again in 10 min/),
    ).toBeInTheDocument();
  });

  it("shows an empty queue and an error with retry", async () => {
    db.me = makeMe({ roles: ["marshal"] });
    server.use(
      http.get(`${API_BASE_URL}/marshal/queue`, () =>
        HttpResponse.json({
          ...queue,
          orders: [],
          counts: { placed: 0, at_point: 0, handed_over: 0 },
        }),
      ),
    );
    const { unmount } = renderApp(<MarshalPage />);
    expect(await screen.findByText("No orders yet")).toBeInTheDocument();
    unmount();
    server.use(http.get(`${API_BASE_URL}/marshal/queue`, () => problem("internal-error", 500)));
    renderApp(<MarshalPage />);
    expect(await screen.findByRole("button", { name: /try again/i })).toBeInTheDocument();
  });
});
