import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { Route, Routes, useLocation } from "react-router";
import { API_BASE_URL } from "@/lib/env";
import { makeDrop, makeRoom } from "@/test/m1";
import { CSRF, db, makeMe, problem, server } from "@/test/msw";
import { renderApp } from "@/test/render";
import { CreateRoomPage } from "./CreateRoomPage";

const address = {
  id: "addr1",
  label: "College",
  summary: "Gate 1, SVKM campus",
  is_default: true,
  distance_m: 40,
  near_campus: true,
};

function serve(addresses: object[] = [address]) {
  server.use(
    http.get(`${API_BASE_URL}/auth/csrf`, () => HttpResponse.json({ csrf_token: CSRF })),
    http.get(`${API_BASE_URL}/campus/today`, () =>
      HttpResponse.json({
        date: "2026-12-16",
        now: "2026-12-16T06:00:00Z",
        campus: { id: "c1", code: "DJSCE", name: "SVKM DJSCE" },
        section: null,
        my_drop: makeDrop(),
        drops: [makeDrop()],
        has_breaks_today: true,
      }),
    ),
    http.get(`${API_BASE_URL}/swiggy/addresses`, () =>
      HttpResponse.json({ addresses, page: 1, has_more: false, campus_hint: "Pick Gate 1." }),
    ),
    http.get(`${API_BASE_URL}/restaurants`, () =>
      HttpResponse.json({
        restaurants: [
          {
            id: "rest1",
            name: "Fictional Wraps (Ad)",
            cuisines: ["Rolls"],
            rating_text: "4.7",
            eta_text: "20-30 MINS",
            distance_text: "1.7 km",
            cost_for_two_text: "₹200 for two",
            veg_only: null,
          },
        ],
        next_offset: null,
        radius_m: 3000,
        powered_by_swiggy: true,
      }),
    ),
  );
}

function Where() {
  return <p data-testid="where">{useLocation().pathname}</p>;
}
const open = () =>
  renderApp(
    <Routes>
      <Route path="/drop/new" element={<CreateRoomPage />} />
      <Route path="*" element={<Where />} />
    </Routes>,
    "/drop/new",
  );

describe("CreateRoomPage", () => {
  beforeEach(() => {
    db.me = makeMe({ swiggy_connected: true, profile_complete: true });
  });

  it("asks a host without Swiggy to connect", async () => {
    db.me = makeMe({ swiggy_connected: false });
    serve();
    open();
    expect(await screen.findByText("Connect Swiggy to host")).toBeInTheDocument();
  });

  it("explains how to fix an account with no saved address, with a retry", async () => {
    serve([]);
    open();
    expect(await screen.findByText("No saved Swiggy addresses")).toBeInTheDocument();
    expect(
      screen.getByText(/Save your campus address in the Swiggy app, then come back/),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Check again" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Create room" })).toBeDisabled();
  });

  it("creates a room only after address, restaurant and cart-replace acknowledgement", async () => {
    serve();
    let key: string | null = null;
    let body: unknown;
    server.use(
      http.post(`${API_BASE_URL}/rooms`, async ({ request }) => {
        key = request.headers.get("Idempotency-Key");
        body = await request.json();
        return HttpResponse.json(makeRoom(), { status: 201 });
      }),
    );
    open();
    await userEvent.click(await screen.findByRole("radio", { name: /College/ }));
    await userEvent.type(screen.getByLabelText("Search restaurants"), "wrap");
    await userEvent.click(screen.getByRole("button", { name: "Search" }));
    expect(await screen.findByText("Fictional Wraps (Ad)")).toBeInTheDocument();
    expect(screen.getByText("4.7")).toBeInTheDocument();
    expect(screen.getByText("₹200 for two")).toBeInTheDocument();
    expect(screen.getByTestId("powered-by-swiggy")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Select Fictional Wraps (Ad)" }));
    const create = screen.getByRole("button", { name: "Create room" });
    expect(create).toBeDisabled();
    await userEvent.click(screen.getByRole("checkbox"));
    await userEvent.click(create);
    await waitFor(() => expect(screen.getByTestId("where")).toHaveTextContent("/r/7K3QMD"));
    expect(key).toMatch(/^[0-9a-f-]{36}$/);
    expect(body).toMatchObject({
      address_id: "addr1",
      restaurant_id: "rest1",
      replace_swiggy_cart_ack: true,
    });
  });

  it("links to the existing room when already hosting", async () => {
    serve();
    server.use(
      http.post(`${API_BASE_URL}/rooms`, () =>
        problem("already-hosting-in-drop", 409, { room_code: "ABC123" } as never),
      ),
    );
    open();
    await userEvent.click(await screen.findByRole("radio", { name: /College/ }));
    await userEvent.type(screen.getByLabelText("Search restaurants"), "wrap");
    await userEvent.click(screen.getByRole("button", { name: "Search" }));
    await userEvent.click(await screen.findByRole("button", { name: /^Select / }));
    await userEvent.click(screen.getByRole("checkbox"));
    await userEvent.click(screen.getByRole("button", { name: "Create room" }));
    expect(await screen.findByRole("link", { name: "Go to your room" })).toHaveAttribute(
      "href",
      "/r/ABC123",
    );
  });
});
