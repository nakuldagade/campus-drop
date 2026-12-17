import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { Route, Routes, useLocation } from "react-router";
import type { ConfirmationOut, RoomState } from "@/lib/api";
import { API_BASE_URL } from "@/lib/env";
import { CSRF, server } from "@/test/msw";
import { PRICING, makeDrop, makeRoom, makeSynced } from "@/test/m1";
import { renderApp } from "@/test/render";
import { keys } from "../api";
import { CheckoutPage } from "./CheckoutPage";

const confirmation: ConfirmationOut = {
  confirmation_token: "tok.123",
  expires_at: new Date(Date.now() + 300_000).toISOString(),
  room_version: 3,
  summary: {
    restaurant_name: "Fictional Wraps",
    payment_method: "COD",
    drop: makeDrop(),
    items: makeSynced().items,
    pricing: PRICING,
    coupon: null,
    shares_preview: [],
    late_warning: false,
    cancel_note: "To cancel after placing, use the Swiggy app.",
  },
};

function Where() {
  return <p data-testid="where">{useLocation().pathname}</p>;
}

describe("CheckoutPage", () => {
  it("opens the order even when the room is seen as ordered before placing returns", async () => {
    let room: RoomState = makeRoom({ status: "LOCKED", synced_cart: makeSynced() });
    let answer: () => void = () => {};
    const placing = new Promise<void>((resolve) => (answer = resolve));
    server.use(
      http.get(`${API_BASE_URL}/rooms/7K3QMD/state`, () => HttpResponse.json(room)),
      http.get(`${API_BASE_URL}/rooms/7K3QMD/payment-options`, () =>
        HttpResponse.json({ cod: true, upi: false, default: "COD" }),
      ),
      http.get(`${API_BASE_URL}/rooms/7K3QMD/coupons`, () =>
        HttpResponse.json({ coupons: [], applied: null, suggested: null }),
      ),
      http.get(`${API_BASE_URL}/auth/csrf`, () => HttpResponse.json({ csrf_token: CSRF })),
      http.post(`${API_BASE_URL}/rooms/7K3QMD/confirmation`, () =>
        HttpResponse.json(confirmation, { status: 201 }),
      ),
      http.post(`${API_BASE_URL}/rooms/7K3QMD/place`, async () => {
        await placing;
        return HttpResponse.json(
          { order_id: "ord-1", room_status: "PLACED", payment: null, message: "ok" },
          { status: 201 },
        );
      }),
    );
    const { client } = renderApp(
      <Routes>
        <Route path="/r/:code/checkout" element={<CheckoutPage />} />
        <Route path="*" element={<Where />} />
      </Routes>,
      "/r/7K3QMD/checkout",
    );

    await userEvent.click(await screen.findByRole("button", { name: "Review order" }));
    await userEvent.click(await screen.findByRole("button", { name: /Place order/ }));
    room = makeRoom({ status: "PLACED", version: 4, current_order_id: "ord-1" });
    await client.refetchQueries({ queryKey: keys.roomState("7K3QMD") });
    await new Promise((r) => setTimeout(r, 100)); // let the page re-render with the new status
    answer();

    await waitFor(() => expect(screen.getByTestId("where")).toHaveTextContent("/orders/ord-1"));
  });
});
