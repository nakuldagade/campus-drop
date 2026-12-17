import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { Route, Routes } from "react-router";
import { API_BASE_URL } from "@/lib/env";
import { HOST_ID, MEMBER_ID, makeOrder, makePayment, makeRoom, makeSplit } from "@/test/m1";
import { CSRF, server } from "@/test/msw";
import { renderApp } from "@/test/render";
import type { OrderOut, RoomState, SplitOut } from "@/lib/api";
import { OrderPage } from "./OrderPage";

function serve(order: OrderOut, opts: { room?: RoomState; split?: SplitOut; track?: object } = {}) {
  server.use(
    http.get(`${API_BASE_URL}/auth/csrf`, () => HttpResponse.json({ csrf_token: CSRF })),
    http.get(`${API_BASE_URL}/orders/${order.id}`, () => HttpResponse.json(order)),
    http.get(`${API_BASE_URL}/rooms/${order.room_code}/state`, () =>
      HttpResponse.json(opts.room ?? makeRoom({ status: order.room_status })),
    ),
    http.get(`${API_BASE_URL}/orders/${order.id}/split`, () =>
      HttpResponse.json(opts.split ?? makeSplit()),
    ),
    http.get(`${API_BASE_URL}/orders/${order.id}/track`, () =>
      HttpResponse.json(
        opts.track ?? {
          order_id: order.id,
          room_status: "TRACKING",
          swiggy_status_text: "Out for delivery",
          eta_text: "10 mins",
          track_url: "https://www.swiggy.com/track/abc",
          fetched_at: "2026-12-16T06:10:00Z",
          cached: false,
          next_poll_after_ms: 10000,
          powered_by_swiggy: true,
        },
      ),
    ),
  );
}
const open = (o: OrderOut) =>
  renderApp(
    <Routes>
      <Route path="/orders/:id" element={<OrderPage />} />
    </Routes>,
    `/orders/${o.id}`,
  );

describe("OrderPage", () => {
  it("COD placed: confirmation, pickup code, tracking, badge and split", async () => {
    const o = makeOrder();
    serve(o);
    open(o);
    expect(await screen.findByTestId("order-title")).toHaveTextContent("Order placed with Swiggy");
    expect(await screen.findByTestId("pickup-code")).toHaveTextContent("4729");
    expect(await screen.findByTestId("swiggy-status")).toHaveTextContent("Out for delivery");
    expect(screen.getAllByTestId("powered-by-swiggy").length).toBeGreaterThanOrEqual(2);
    expect(screen.getByRole("link", { name: /Open in Swiggy/ })).toHaveAttribute(
      "href",
      "https://www.swiggy.com/track/abc",
    );
    expect(await screen.findAllByTestId("split-entry")).toHaveLength(2);
    expect(screen.getByText(/Campus Drop never moves money/)).toBeInTheDocument();
  });

  it("UPI pending payment is never shown as placed and has no pickup code or split", async () => {
    const o = makeOrder({
      room_status: "PENDING_PAYMENT",
      payment_method: "UPI",
      pickup: { ...makeOrder().pickup, code: null },
      payment: makePayment(),
    });
    serve(o);
    server.use(
      http.get(`${API_BASE_URL}/orders/${o.id}/payment-status`, () =>
        HttpResponse.json({
          order_id: o.id,
          room_status: "PENDING_PAYMENT",
          payment: makePayment(),
        }),
      ),
    );
    open(o);
    expect(await screen.findByText("Waiting for your UPI payment.")).toBeInTheDocument();
    expect(screen.getByText(/not placed until Swiggy confirms the payment/)).toBeInTheDocument();
    expect(screen.queryByText(/Order placed/)).toBeNull();
    expect(screen.queryByTestId("pickup-code")).toBeNull();
    expect(screen.queryByText("Split")).toBeNull();
    expect(screen.getByRole("link", { name: /Open the payment page/ })).toHaveAttribute(
      "href",
      "https://pay.example.test/bridge/abc",
    );
  });

  it("falls back to the Swiggy app when there is no bridge URL, and refuses a javascript: URL", async () => {
    const o = makeOrder({
      room_status: "PENDING_PAYMENT",
      payment_method: "UPI",
      payment: makePayment({ bridge_url: "javascript:alert(1)" }),
    });
    serve(o);
    server.use(
      http.get(`${API_BASE_URL}/orders/${o.id}/payment-status`, () =>
        HttpResponse.json({
          order_id: o.id,
          room_status: "PENDING_PAYMENT",
          payment: makePayment({ bridge_url: "javascript:alert(1)" }),
        }),
      ),
    );
    open(o);
    expect(await screen.findByText("Open the Swiggy app to pay.")).toBeInTheDocument();
  });

  it("unresolved payment says don't pay twice and offers a throttled re-check", async () => {
    const p = makePayment({
      state: "unresolved",
      next_poll_after_ms: null,
      bridge_url: null,
      message: "We couldn't confirm your payment. Check the Swiggy app. Don't pay twice.",
    });
    const o = makeOrder({ room_status: "PENDING_PAYMENT", payment_method: "UPI", payment: p });
    serve(o);
    let calls = 0;
    server.use(
      http.get(`${API_BASE_URL}/orders/${o.id}/payment-status`, () => {
        calls += 1;
        return HttpResponse.json({ order_id: o.id, room_status: "PENDING_PAYMENT", payment: p });
      }),
    );
    open(o);
    expect(await screen.findByText(/Don't pay twice/)).toBeInTheDocument();
    await waitFor(() => expect(calls).toBe(1));
    await userEvent.click(screen.getByRole("button", { name: "Check again" }));
    await waitFor(() => expect(calls).toBe(2));
    expect(screen.getByRole("button", { name: /Check again in/ })).toBeDisabled();
  });

  it("a member sees that the host is paying, without calling payment-status", async () => {
    const o = makeOrder({
      room_status: "PENDING_PAYMENT",
      is_host: false,
      payment_method: "UPI",
      payment: makePayment(),
    });
    serve(o);
    open(o);
    expect(await screen.findByText("The host is paying by UPI")).toBeInTheDocument();
  });

  it("an ambiguous placement shows the checking notice and no actions", async () => {
    const o = makeOrder({
      room_status: "PLACING",
      checking: true,
      placed_at: null,
      pickup: { ...makeOrder().pickup, code: null },
    });
    serve(o);
    open(o);
    expect(await screen.findByTestId("checking-notice")).toHaveTextContent("Don't place it again");
    expect(screen.queryByRole("button", { name: /place/i })).toBeNull();
  });

  it.each([
    ["FAILED", /did not go through/],
    ["CANCELLED", /Order cancelled/],
    ["CART_CHANGED", /The cart changed/],
  ] as const)("shows terminal copy for %s", async (status, re) => {
    const o = makeOrder({ room_status: status, pickup: { ...makeOrder().pickup, code: null } });
    serve(o);
    open(o);
    expect((await screen.findAllByText(re)).length).toBeGreaterThan(0);
    expect(screen.queryByTestId("pickup-code")).toBeNull();
  });

  it("split ledger: a member marks paid and sees the UPI link; the host confirms", async () => {
    const o = makeOrder({ is_host: false });
    const split = makeSplit();
    serve(o, {
      room: makeRoom({ status: "PLACED", me: { member_id: MEMBER_ID, is_host: false } }),
      split,
    });
    server.use(
      http.post(`${API_BASE_URL}/orders/${o.id}/split/${MEMBER_ID}/mark-paid`, () =>
        HttpResponse.json({
          ...split,
          entries: split.entries.map((e) =>
            e.member_id === MEMBER_ID
              ? { ...e, status: "marked_paid", marked_paid_at: "2026-12-16T06:20:00Z" }
              : e,
          ),
        }),
      ),
    );
    open(o);
    const rows = await screen.findAllByTestId("split-entry");
    expect(within(rows[0]!).getByText("Confirmed")).toBeInTheDocument();
    expect(within(rows[1]!).getByText("Due")).toBeInTheDocument();
    expect(within(rows[1]!).getByRole("link", { name: /UPI app/ })).toHaveAttribute(
      "href",
      expect.stringMatching(/^upi:\/\/pay\?/),
    );
    expect(within(rows[1]!).getByText("₹176.25")).toBeInTheDocument();
    await userEvent.click(within(rows[1]!).getByRole("button", { name: "I've paid the host" }));
    expect(await screen.findByText("Marked paid")).toBeInTheDocument();
  });

  it("the host sees Confirm received and the optional UPI ID form with its copy", async () => {
    const o = makeOrder();
    serve(o, { room: makeRoom({ status: "PLACED", me: { member_id: HOST_ID, is_host: true } }) });
    open(o);
    expect(
      await screen.findByRole("button", { name: "Confirm received from Ravi" }),
    ).toBeInTheDocument();
    expect(screen.getByText(/We never use it to charge anyone/)).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText(/Your UPI ID/), "not a vpa");
    await userEvent.click(screen.getByRole("button", { name: "Replace UPI ID" }));
    expect(await screen.findByText("Enter an ID like name@bank")).toBeInTheDocument();
  });

  it("tracking does not refetch itself when the room status moves on (10 s floor)", async () => {
    const o = makeOrder();
    serve(o);
    let calls = 0;
    server.use(
      http.get(`${API_BASE_URL}/orders/${o.id}/track`, () => {
        calls += 1;
        return HttpResponse.json({
          order_id: o.id,
          room_status: "TRACKING",
          swiggy_status_text: "Out for delivery",
          eta_text: null,
          track_url: null,
          fetched_at: "2026-12-16T06:10:00Z",
          cached: false,
          next_poll_after_ms: 10000,
          powered_by_swiggy: true,
        });
      }),
    );
    open(o);
    await screen.findByText("Out for delivery");
    await new Promise((r) => setTimeout(r, 400));
    expect(calls).toBe(1);
  });

  it("shows a retryable error", async () => {
    server.use(
      http.get(`${API_BASE_URL}/orders/x1`, () =>
        HttpResponse.json(
          { type: "urn:campus-drop:problem:internal-error", title: "boom", status: 500 },
          { status: 500 },
        ),
      ),
    );
    renderApp(
      <Routes>
        <Route path="/orders/:id" element={<OrderPage />} />
      </Routes>,
      "/orders/x1",
    );
    expect(await screen.findByRole("button", { name: /try again/i })).toBeInTheDocument();
  });
});
