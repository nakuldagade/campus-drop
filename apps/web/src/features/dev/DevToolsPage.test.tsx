import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http } from "msw";
import type { DevToolsOut } from "@/lib/api";
import { API_BASE_URL } from "@/lib/env";
import { db, makeMe, problem, server } from "@/test/msw";
import { renderApp } from "@/test/render";
import { DevToolsPage } from "./DevToolsPage";

const tool = (name: string, description: string) => ({
  name,
  title: null,
  description,
  input_schema: { type: "object", properties: { query: { type: "string" } } },
  output_schema: null,
  annotations: null,
});
const payload: DevToolsOut = {
  mode: "fake",
  generated_at: "2026-12-15T06:30:00Z",
  servers: [
    {
      server: "food",
      status: "ok",
      cached: true,
      fetched_at: "2026-12-15T06:25:00Z",
      tool_count: 2,
      tools: [
        tool("search_restaurants", "Find restaurants"),
        tool("get_food_orders", "List orders"),
      ],
      error: null,
    },
    {
      server: "dineout",
      status: "error",
      cached: false,
      fetched_at: null,
      tool_count: 0,
      tools: [],
      error: { type: "swiggy-upstream-error", title: "Upstream error" },
    },
  ],
};

function setup() {
  db.me = makeMe();
  db.swiggy = { connected: true, connected_at: null, expires_at: null, scope: null };
  db.devTools = payload;
}

describe("DevToolsPage", () => {
  it("groups tools by server, shows mode and the Powered by Swiggy badge", async () => {
    setup();
    renderApp(<DevToolsPage />);
    const food = await screen.findByRole("region", { name: "Food tools" });
    expect(within(food).getByText("search_restaurants")).toBeInTheDocument();
    expect(screen.getByText("fake mode")).toBeInTheDocument();
    expect(screen.getByText("Powered by Swiggy")).toBeInTheDocument();
  });

  it("shows a per-server failure without hiding the other servers", async () => {
    setup();
    renderApp(<DevToolsPage />);
    const dineout = await screen.findByRole("region", { name: "Dineout tools" });
    expect(within(dineout).getByRole("alert")).toHaveTextContent("Upstream error");
    expect(screen.getByRole("region", { name: "Food tools" })).toBeInTheDocument();
  });

  it("filters by name or description", async () => {
    setup();
    const user = userEvent.setup();
    renderApp(<DevToolsPage />);
    await screen.findByText("search_restaurants");
    await user.type(screen.getByRole("searchbox", { name: "Search tools" }), "orders");
    expect(screen.queryByText("search_restaurants")).not.toBeInTheDocument();
    expect(screen.getByText("get_food_orders")).toBeInTheDocument();
  });

  it("shows the input schema", async () => {
    setup();
    const user = userEvent.setup();
    renderApp(<DevToolsPage />);
    await user.click(await screen.findByText("search_restaurants"));
    expect(screen.getByLabelText("Input schema for search_restaurants")).toHaveTextContent(
      '"query"',
    );
  });

  it("shows an empty state when nothing matches", async () => {
    setup();
    const user = userEvent.setup();
    renderApp(<DevToolsPage />);
    await screen.findByText("search_restaurants");
    await user.type(screen.getByRole("searchbox"), "zzzz");
    expect(screen.getByText("Try a different search.")).toBeInTheDocument();
  });

  it("asks to connect Swiggy when not connected", async () => {
    db.me = makeMe();
    renderApp(<DevToolsPage />);
    expect(await screen.findByText("Connect Swiggy first")).toBeInTheDocument();
  });

  it("explains when the API has dev routes switched off", async () => {
    setup();
    server.use(http.get(`${API_BASE_URL}/dev/swiggy/tools`, () => problem("not-found", 404)));
    renderApp(<DevToolsPage />);
    expect(await screen.findByText("Not available here")).toBeInTheDocument();
  });

  it("shows an error with retry for other failures", async () => {
    setup();
    server.use(http.get(`${API_BASE_URL}/dev/swiggy/tools`, () => problem("internal-error", 500)));
    renderApp(<DevToolsPage />);
    expect(await screen.findByRole("button", { name: /try again/i })).toBeInTheDocument();
  });

  it("shows a loading state first", () => {
    setup();
    renderApp(<DevToolsPage />);
    expect(screen.getByRole("status", { name: "Loading tools" })).toBeInTheDocument();
  });
});
