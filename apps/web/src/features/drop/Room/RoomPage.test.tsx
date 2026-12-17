import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { Route, Routes } from "react-router";
import type { RoomState } from "@/lib/api";
import { API_BASE_URL } from "@/lib/env";
import { useDraftStore } from "@/lib/uiStore";
import { MEMBER_ID, makeDrop, makeRoom } from "@/test/m1";
import { CSRF, problem, server } from "@/test/msw";
import { renderApp } from "@/test/render";
import { RoomPage } from "./RoomPage";

const item = (over: object) => ({
  id: "m1",
  name: "Paneer wrap",
  description: null,
  price_paise: 15000,
  is_veg: true,
  in_stock: true,
  customisable: false,
  orderable: true,
  ...over,
});

const MENU = {
  restaurant: { id: "rest1", name: "Fictional Wraps", is_open: true },
  categories: [
    {
      name: "Wraps",
      items: [
        item({}),
        item({
          id: "m2",
          name: "Veg thali",
          customisable: true,
          default_variation_text: "Ghee Tawa Paratha (3) · Dal Makhani · Gulab Jamun",
        }),
        item({ id: "m3", name: "Sold out roll", in_stock: false, orderable: false }),
        item({ id: "m4", name: "Build a bowl", customisable: true, orderable: false }),
      ],
    },
  ],
  page: 1,
  has_more: false,
  powered_by_swiggy: true,
};

function serve(state: RoomState | null) {
  server.use(
    http.get(`${API_BASE_URL}/auth/csrf`, () => HttpResponse.json({ csrf_token: CSRF })),
    http.get(`${API_BASE_URL}/rooms/7K3QMD`, () =>
      HttpResponse.json({
        preview: {
          code: "7K3QMD",
          status: "DRAFT",
          restaurant: { id: "rest1", name: "Fictional Wraps" },
          host_display_name: "Asha",
          member_count: 1,
          drop: makeDrop(),
          joinable: true,
        },
        state,
      }),
    ),
    http.get(`${API_BASE_URL}/rooms/7K3QMD/state`, () => new HttpResponse(null, { status: 204 })),
    http.get(`${API_BASE_URL}/rooms/7K3QMD/menu`, () => HttpResponse.json(MENU)),
  );
}

const open = () =>
  renderApp(
    <Routes>
      <Route path="/r/:code" element={<RoomPage />} />
    </Routes>,
    "/r/7K3QMD",
  );

const asMember = () => makeRoom({ me: { member_id: MEMBER_ID, is_host: false } });

describe("RoomPage", () => {
  beforeEach(() => useDraftStore.setState({ drafts: {} }));

  it("the host cannot lock while their own change is still saving", async () => {
    let save: () => void = () => {};
    const saved = new Promise<void>((resolve) => (save = resolve));
    serve(makeRoom());
    server.use(
      http.put(`${API_BASE_URL}/rooms/7K3QMD/lines`, async () => {
        await saved;
        return HttpResponse.json(makeRoom({ version: 4 }));
      }),
    );
    open();
    const lock = await screen.findByRole("button", { name: "Lock room" });
    expect(lock).toBeEnabled();
    await userEvent.click(await screen.findByRole("button", { name: "Add one more Paneer wrap" }));
    await waitFor(() => expect(lock).toBeDisabled());
    save();
    await waitFor(() => expect(lock).toBeEnabled());
  });

  it("lets a visitor join without a Swiggy account", async () => {
    serve(null);
    server.use(http.post(`${API_BASE_URL}/rooms/7K3QMD/join`, () => HttpResponse.json(asMember())));
    open();
    expect(await screen.findByText(/do not need a Swiggy account/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Join room" }));
    expect(await screen.findByRole("region", { name: "Room cart" })).toBeInTheDocument();
  });

  it("shows per-member subtotals, badge, invite code and default variants", async () => {
    serve(asMember());
    open();
    const cart = await screen.findByRole("region", { name: "Room cart" });
    const rows = within(cart).getAllByTestId("member-lines");
    expect(rows[0]).toHaveTextContent("Asha (host)");
    expect(rows[0]).toHaveTextContent("₹300");
    expect(rows[1]).toHaveTextContent("Ravi (you)");
    expect(within(cart).getByTestId("powered-by-swiggy")).toBeInTheDocument();
    expect(screen.getByTestId("invite-code")).toHaveTextContent("7K3QMD");
    expect(
      await screen.findByText("Includes: Ghee Tawa Paratha (3) · Dal Makhani · Gulab Jamun"),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Add Veg thali" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "Add Sold out roll" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Add Build a bowl" })).toBeDisabled();
    expect(screen.getByText("Customise in a later version")).toBeInTheDocument();
  });

  it("saves only item ids and quantities, with If-Match set to the room version", async () => {
    serve(asMember());
    let ifMatch: string | null = null;
    let body: unknown;
    server.use(
      http.put(`${API_BASE_URL}/rooms/7K3QMD/lines`, async ({ request }) => {
        ifMatch = request.headers.get("If-Match");
        body = await request.json();
        return HttpResponse.json({ ...asMember(), version: 4 });
      }),
    );
    open();
    await userEvent.click(await screen.findByRole("button", { name: "Add one more Paneer wrap" }));
    await waitFor(() => expect(body).toEqual({ lines: [{ menu_item_id: "m1", quantity: 2 }] }));
    expect(ifMatch).toBe('"3"');
  });

  it("shows the server's total when the cap rejects an add, and offers a split", async () => {
    serve(asMember());
    server.use(
      http.put(`${API_BASE_URL}/rooms/7K3QMD/lines`, () =>
        problem("cart-cap-exceeded", 409, {
          cap_paise: 100000,
          total_paise: 105000,
          split_suggested: true,
        } as never),
      ),
    );
    open();
    await userEvent.click(await screen.findByRole("button", { name: "Add one more Paneer wrap" }));
    await waitFor(() =>
      expect(screen.getByTestId("cap-meter")).toHaveAttribute("data-state", "blocked"),
    );
    expect(screen.getByTestId("cap-meter")).toHaveTextContent("it would make ₹1,050");
    await userEvent.click(screen.getByRole("button", { name: "Split into a second room" }));
    expect(await screen.findByRole("alertdialog")).toHaveTextContent("second room");
  });

  it("shows the locked banner and hides the menu once locked", async () => {
    serve(makeRoom({ status: "LOCKED" }));
    open();
    expect(await screen.findByTestId("locked-banner")).toHaveTextContent("Room locked");
    expect(screen.queryByRole("heading", { name: "Menu" })).toBeNull();
    expect(screen.getByRole("link", { name: "Review and pay" })).toHaveAttribute(
      "href",
      "/r/7K3QMD/checkout",
    );
  });
});
