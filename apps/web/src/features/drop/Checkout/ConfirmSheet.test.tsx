import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { Route, Routes, useLocation } from "react-router";
import type { ConfirmationOut } from "@/lib/api";
import { API_BASE_URL } from "@/lib/env";
import { CSRF, problem, server } from "@/test/msw";
import { PRICING, makeDrop, makeSynced } from "@/test/m1";
import { renderApp } from "@/test/render";
import { ConfirmSheet } from "./ConfirmSheet";

const confirmation = (over: Partial<ConfirmationOut["summary"]> = {}): ConfirmationOut => ({
  confirmation_token: "tok.123",
  expires_at: new Date(Date.now() + 300_000).toISOString(),
  room_version: 5,
  summary: {
    restaurant_name: "Fictional Wraps",
    payment_method: "COD",
    drop: makeDrop(),
    items: makeSynced().items,
    pricing: PRICING,
    coupon: null,
    shares_preview: [{ member_id: "m", display_name: "Asha", amount_due_paise: 50250 }],
    late_warning: false,
    cancel_note: "To cancel after placing, use the Swiggy app.",
    ...over,
  },
});

function Where() {
  return <p data-testid="where">{useLocation().pathname}</p>;
}
function setup(c = confirmation()) {
  return renderApp(
    <Routes>
      <Route
        path="/"
        element={<ConfirmSheet code="7K3QMD" confirmation={c} onClose={() => {}} />}
      />
      <Route path="*" element={<Where />} />
    </Routes>,
  );
}

describe("ConfirmSheet", () => {
  it("shows server money, the badge and the cancel note", () => {
    setup();
    expect(screen.getByTestId("to-pay")).toHaveTextContent("₹502.50");
    expect(screen.getByTestId("powered-by-swiggy")).toBeInTheDocument();
    expect(screen.getByText("To cancel after placing, use the Swiggy app.")).toBeInTheDocument();
  });

  it("a double tap sends one request with one Idempotency-Key and disables the button", async () => {
    const keys: (string | null)[] = [];
    server.use(
      http.get(`${API_BASE_URL}/auth/csrf`, () => HttpResponse.json({ csrf_token: CSRF })),
      http.post(`${API_BASE_URL}/rooms/7K3QMD/place`, async ({ request }) => {
        keys.push(request.headers.get("Idempotency-Key"));
        await new Promise((r) => setTimeout(r, 50));
        return HttpResponse.json(
          { order_id: "ord-1", room_status: "PLACED", payment: null, message: "ok" },
          { status: 201 },
        );
      }),
    );
    setup();
    const btn = screen.getByRole("button", { name: /Place order/ });
    await userEvent.dblClick(btn);
    expect(btn).toBeDisabled();
    await waitFor(() => expect(screen.getByTestId("where")).toHaveTextContent("/orders/ord-1"));
    expect(keys).toHaveLength(1);
    expect(keys[0]).toMatch(/^[0-9a-f-]{36}$/);
  });

  it("after a network failure it offers a safe re-check with the SAME key", async () => {
    const keys: (string | null)[] = [];
    let n = 0;
    server.use(
      http.get(`${API_BASE_URL}/auth/csrf`, () => HttpResponse.json({ csrf_token: CSRF })),
      http.post(`${API_BASE_URL}/rooms/7K3QMD/place`, ({ request }) => {
        keys.push(request.headers.get("Idempotency-Key"));
        n += 1;
        if (n === 1) return HttpResponse.error();
        return HttpResponse.json(
          { order_id: "ord-2", room_status: "PLACING", payment: null, message: "checking" },
          { status: 202 },
        );
      }),
    );
    setup();
    await userEvent.click(screen.getByRole("button", { name: /Place order/ }));
    expect(
      await screen.findByText(/couldn't confirm whether your order was placed/),
    ).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Check again" }));
    await waitFor(() => expect(screen.getByTestId("where")).toHaveTextContent("/orders/ord-2"));
    expect(keys).toHaveLength(2);
    expect(keys[0]).toBe(keys[1]);
  });

  it("a definite refusal removes the place button and explains", async () => {
    server.use(
      http.get(`${API_BASE_URL}/auth/csrf`, () => HttpResponse.json({ csrf_token: CSRF })),
      http.post(`${API_BASE_URL}/rooms/7K3QMD/place`, () => problem("cart-changed", 409)),
    );
    setup();
    await userEvent.click(screen.getByRole("button", { name: /Place order/ }));
    expect(
      await screen.findByText(/The cart changed before we could place it/),
    ).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Place order/ })).toBeNull();
  });

  it("an UPI sheet never says the order is placed", () => {
    setup(confirmation({ payment_method: "UPI" }));
    expect(screen.getByText(/not placed until Swiggy confirms the payment/)).toBeInTheDocument();
  });

  it("is disabled once the confirmation has expired", () => {
    setup({ ...confirmation(), expires_at: new Date(Date.now() - 1000).toISOString() });
    expect(screen.getByRole("button", { name: /Place order/ })).toBeDisabled();
    expect(screen.getByText("This review has expired.")).toBeInTheDocument();
  });
});
