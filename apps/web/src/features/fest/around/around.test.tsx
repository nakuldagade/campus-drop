import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { Route, Routes } from "react-router";
import { API_BASE_URL } from "@/lib/env";
import { CSRF, problem, server } from "@/test/msw";
import { renderApp } from "@/test/render";
import { DineoutSlotsPage } from "./DineoutSlotsPage";
import { SceneOrderPage } from "./SceneOrderPage";

const A = (p: string) => `${API_BASE_URL}/${p}`;
const slots = {
  restaurant: { id: "d1", name: "Demo Bistro" },
  days: [
    {
      date: "2027-03-17",
      slots: [
        {
          slot_id: "1",
          reservation_time: 1805000000,
          display_time: "7:00 pm",
          group: "Dinner",
          deals: [
            {
              item_id: "free",
              title: "Free table",
              is_free: true,
              booking_price_paise: 0,
              bookable_here: true,
            },
            {
              item_id: "paid",
              title: "Chef's menu",
              is_free: false,
              booking_price_paise: 49900,
              bookable_here: false,
            },
          ],
        },
      ],
    },
  ],
  paid_deal_note: "Paid deals can be booked in the Swiggy app.",
  powered_by_swiggy: true,
};
const confirmation = () => ({
  confirmation_token: "signed-token",
  expires_at: new Date(Date.now() + 300_000).toISOString(),
  booking_ref: "b1",
  summary: {
    restaurant_name: "Demo Bistro",
    date: "2027-03-17",
    display_time: "7:00 pm",
    guest_count: 2,
    deal_title: "Free table",
    price_paise: 0,
  },
});

const page = () =>
  renderApp(
    <Routes>
      <Route path="/t/:id" element={<DineoutSlotsPage />} />
    </Routes>,
    "/t/d1",
  );

describe("Dineout booking", () => {
  const sent: unknown[] = [];
  beforeEach(() => {
    sent.length = 0;
    server.use(
      http.get(A("auth/csrf"), () => HttpResponse.json({ csrf_token: CSRF })),
      http.get(A("dineout/d1/slots"), () => HttpResponse.json(slots)),
      http.post(A("dineout/confirmation"), () =>
        HttpResponse.json(confirmation(), { status: 201 }),
      ),
    );
  });
  const open = async () => {
    await userEvent.click(await screen.findByRole("button", { name: /Book Free table/ }));
    return screen.findByRole("alertdialog");
  };

  it("needs a confirm step, then sends the signed token once", async () => {
    server.use(
      http.post(A("dineout/book"), async ({ request }) => {
        sent.push(await request.json());
        return HttpResponse.json(
          {
            booking_ref: "b1",
            status: "confirmed",
            restaurant_name: "Demo Bistro",
            display_time: "7:00 pm",
            guest_count: 2,
            message: "Table booked. Show it at the restaurant.",
            powered_by_swiggy: true,
          },
          { status: 201 },
        );
      }),
    );
    page();
    await open();
    expect(screen.queryByRole("button", { name: /Book Chef/ })).not.toBeInTheDocument();
    expect(sent).toHaveLength(0);
    await userEvent.dblClick(screen.getByRole("button", { name: "Confirm booking" }));
    expect(await screen.findByTestId("table-result")).toHaveTextContent("Table booked");
    expect(sent).toEqual([{ booking_ref: "b1", confirmation_token: "signed-token" }]);
  });

  it("never offers to resend after an ambiguous failure", async () => {
    server.use(
      http.post(A("dineout/book"), () => {
        sent.push(1);
        return problem("swiggy-timeout", 504);
      }),
    );
    page();
    await open();
    await userEvent.click(screen.getByRole("button", { name: "Confirm booking" }));
    expect(await screen.findByText("We couldn't confirm your booking.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Confirm booking" })).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Check status" })).toHaveAttribute(
      "href",
      "/fest/bookings",
    );
    expect(sent).toHaveLength(1);
  });
});

describe("SceneOrderPage", () => {
  it("shows the UPI QR from the server while payment is pending", async () => {
    const payment = {
      state: "pending",
      bridge_url: null,
      upi_qr_value: "upi://pay?pa=demo@bank",
      next_poll_after_ms: 5000,
      deadline_at: null,
      message: "Waiting for your payment.",
    };
    server.use(
      http.get(A("scenes/orders/o1"), () =>
        HttpResponse.json({
          order_ref: "o1",
          status: "pending_payment",
          event_title: "Demo Gig",
          show_time_ist: "17 Mar, 7 pm",
          guest_count: 1,
          amount_paise: 29900,
          payment,
          powered_by_swiggy: true,
        }),
      ),
      http.get(A("scenes/orders/o1/payment-status"), () =>
        HttpResponse.json({ order_ref: "o1", status: "pending_payment", payment }),
      ),
    );
    renderApp(
      <Routes>
        <Route path="/o/:id" element={<SceneOrderPage />} />
      </Routes>,
      "/o/o1",
    );
    expect(await screen.findByTitle("UPI payment QR code")).toBeInTheDocument();
    expect(screen.getByTestId("booking-status")).toHaveTextContent("Awaiting payment");
    expect(screen.getByTestId("powered-by-swiggy")).toBeInTheDocument();
  });
});
