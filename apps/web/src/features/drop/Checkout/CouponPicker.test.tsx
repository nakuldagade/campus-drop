import { screen } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { API_BASE_URL } from "@/lib/env";
import { makeRoom, makeSynced } from "@/test/m1";
import { server } from "@/test/msw";
import { renderApp } from "@/test/render";
import { CartBreakdown } from "../CartBreakdown";
import { CouponPicker } from "./CouponPicker";

const coupons = {
  payment_method: "COD",
  best: {
    code: "FLAT50",
    title: "Flat 50 off",
    description: null,
    discount_paise: 5000,
    applicable: true,
    valid_for: ["COD", "UPI"],
  },
  coupons: [
    {
      code: "FLAT50",
      title: "Flat 50 off",
      description: null,
      discount_paise: 5000,
      applicable: true,
      valid_for: ["COD", "UPI"],
    },
    {
      code: "BIG",
      title: "Big saver",
      description: "Min order 900",
      discount_paise: null,
      applicable: false,
      valid_for: ["COD"],
    },
  ],
  hidden_for_cod: 2,
  powered_by_swiggy: true,
};

describe("coupons", () => {
  it("lists COD-valid coupons, marks the best, and says how many were hidden", async () => {
    server.use(http.get(`${API_BASE_URL}/rooms/7K3QMD/coupons`, () => HttpResponse.json(coupons)));
    renderApp(
      <CouponPicker
        room={makeRoom({ status: "SYNCED", synced_cart: makeSynced() })}
        method="COD"
      />,
    );
    expect(await screen.findByText("Best discount")).toBeInTheDocument();
    expect(screen.getAllByText("Works with cash on delivery")).toHaveLength(2);
    expect(screen.getByRole("button", { name: "Apply BIG" })).toBeDisabled();
    expect(screen.getByText(/2 coupons hidden/)).toBeInTheDocument();
    expect(screen.getByTestId("powered-by-swiggy")).toBeInTheDocument();
  });

  it("never shows a suggested coupon as applied", async () => {
    server.use(
      http.get(`${API_BASE_URL}/rooms/7K3QMD/coupons`, () =>
        HttpResponse.json({ ...coupons, coupons: [], best: null }),
      ),
    );
    const suggested = {
      code: "SWIGGYIT",
      title: null,
      discount_paise: 0,
      state: "suggested" as const,
    };
    const cart = makeSynced({ coupon: suggested });
    renderApp(
      <>
        <CouponPicker room={makeRoom({ status: "SYNCED", synced_cart: cart })} method="COD" />
        <CartBreakdown items={cart.items} pricing={cart.pricing} coupon={cart.coupon} />
      </>,
    );
    expect((await screen.findAllByText(/Suggested by Swiggy, not applied/)).length).toBeGreaterThan(
      0,
    );
    expect(screen.queryByText(/applied, saving/)).toBeNull();
    expect(screen.queryByText(/Coupon SWIGGYIT applied/)).toBeNull();
    expect(screen.queryByRole("button", { name: "Remove" })).toBeNull();
  });

  it("shows an applied coupon with its server discount and a remove button", async () => {
    server.use(http.get(`${API_BASE_URL}/rooms/7K3QMD/coupons`, () => HttpResponse.json(coupons)));
    const cart = makeSynced({
      coupon: { code: "FLAT50", title: null, discount_paise: 5000, state: "applied" },
    });
    renderApp(
      <CouponPicker room={makeRoom({ status: "SYNCED", synced_cart: cart })} method="COD" />,
    );
    expect(await screen.findByText(/applied, saving/)).toHaveTextContent("₹50");
    expect(screen.getByRole("button", { name: "Remove" })).toBeInTheDocument();
  });
});
