import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import type { DevCall, DevCallsOut } from "@/lib/api";
import { API_BASE_URL } from "@/lib/env";
import { useDevPanelStore } from "@/lib/uiStore";
import { db, makeMe, problem, server } from "@/test/msw";
import { renderApp } from "@/test/render";
import { CallPanel } from "./CallPanel";

const call = (seq: number, over: Partial<DevCall> = {}): DevCall => ({
  seq,
  at: "2026-12-19T10:15:30Z",
  server: "food",
  tool: "get_food_cart",
  status: "ok",
  duration_ms: 18,
  attempts: 1,
  error_class: null,
  ...over,
});
const out = (calls: DevCall[], last_seq: number, mode: "fake" | "live" = "fake"): DevCallsOut => ({
  mode,
  calls,
  last_seq,
});

const CALLS_URL = `${API_BASE_URL}/dev/swiggy/calls`;

beforeEach(() => {
  db.me = makeMe();
  useDevPanelStore.setState({ open: true });
});

describe("CallPanel", () => {
  it("lists calls newest first with server, tool, timing and status", async () => {
    server.use(
      http.get(CALLS_URL, () =>
        HttpResponse.json(
          out(
            [
              call(1, { tool: "flush_food_cart", duration_ms: 20 }),
              call(2, { tool: "update_food_cart", attempts: 2, status: "error" }),
              call(3, { server: "dineout", tool: "book_table" }),
            ],
            3,
          ),
        ),
      ),
    );
    renderApp(<CallPanel />);
    const log = await screen.findByRole("log", { name: /recent swiggy calls/i });
    const rows = within(log).getAllByRole("listitem");
    expect(rows.map((r) => within(r).getByText(/_/).textContent)).toEqual([
      "book_table",
      "update_food_cart",
      "flush_food_cart",
    ]);
    expect(within(rows[0]!).getByText("Dineout")).toBeInTheDocument();
    expect(within(rows[1]!).getByText("2 tries")).toBeInTheDocument();
    expect(within(rows[1]!).getByText("failed")).toBeInTheDocument();
    expect(within(rows[2]!).getByText("20 ms")).toBeInTheDocument();
    expect(screen.getByText(/Swiggy MCP test double/)).toBeInTheDocument();
    expect(screen.getByText("1 failed call in view")).toBeInTheDocument();
  });

  it("says when it is talking to live Swiggy", async () => {
    server.use(http.get(CALLS_URL, () => HttpResponse.json(out([call(1)], 1, "live"))));
    renderApp(<CallPanel />);
    expect(await screen.findByText(/live Swiggy/)).toBeInTheDocument();
  });

  it("starts from the last seen call number on the next poll", async () => {
    const seen: string[] = [];
    server.use(
      http.get(CALLS_URL, ({ request }) => {
        seen.push(new URL(request.url).searchParams.get("since") ?? "");
        return HttpResponse.json(seen.length === 1 ? out([call(7)], 7) : out([call(8)], 8));
      }),
    );
    renderApp(<CallPanel />);
    await screen.findByRole("log");
    expect(
      await screen.findByText("2", { selector: "span" }, { timeout: 4000 }),
    ).toBeInTheDocument();
    expect(seen.slice(0, 2)).toEqual(["0", "7"]);
  });

  it("starts over when the API process restarts and its numbering drops", async () => {
    let n = 0;
    server.use(
      http.get(CALLS_URL, () => {
        n += 1;
        return HttpResponse.json(
          n === 1
            ? out([call(9, { tool: "old_call" })], 9)
            : out([call(1, { tool: "new_call" })], 1),
        );
      }),
    );
    renderApp(<CallPanel />);
    await screen.findByText("old_call");
    expect(await screen.findByText("new_call", {}, { timeout: 4000 })).toBeInTheDocument();
    expect(screen.queryByText("old_call")).not.toBeInTheDocument();
  });

  it("shows an empty state, then clears the list", async () => {
    server.use(http.get(CALLS_URL, () => HttpResponse.json(out([call(1)], 1))));
    const user = userEvent.setup();
    renderApp(<CallPanel />);
    await screen.findByRole("log");
    await user.click(screen.getByRole("button", { name: "Clear" }));
    expect(screen.getByText("No Swiggy calls yet. Use the app.")).toBeInTheDocument();
  });

  it("collapses and expands from the header, and remembers the choice", async () => {
    server.use(http.get(CALLS_URL, () => HttpResponse.json(out([call(1)], 1))));
    const user = userEvent.setup();
    renderApp(<CallPanel />);
    const toggle = await screen.findByRole("button", { name: /swiggy calls/i });
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    await user.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByRole("log")).not.toBeInTheDocument();
    expect(window.localStorage.getItem("dev.callPanel.open")).toBe("0");
  });

  it("renders nothing when signed out", () => {
    db.me = null;
    renderApp(<CallPanel />);
    expect(screen.queryByRole("complementary")).not.toBeInTheDocument();
  });

  it("disappears when the API is not in debug mode (404)", async () => {
    server.use(http.get(CALLS_URL, () => problem("not-found", 404)));
    renderApp(<CallPanel />);
    await vi.waitFor(() => expect(screen.queryByRole("complementary")).not.toBeInTheDocument());
  });
});
