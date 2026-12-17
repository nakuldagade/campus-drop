import { screen } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { API_BASE_URL } from "@/lib/env";
import { makeDrop } from "@/test/m1";
import { problem, server } from "@/test/msw";
import { renderApp } from "@/test/render";
import { DropTimeline, HomeDrops, dropProgress } from "./HomeDrops";

const today = (over = {}) => ({
  date: "2026-12-16",
  now: "2026-12-16T06:00:00Z",
  campus: { id: "c1", code: "DJSCE", name: "SVKM DJSCE" },
  section: null,
  my_drop: makeDrop(),
  drops: [makeDrop()],
  has_breaks_today: true,
  ...over,
});
const serve = (body: object) =>
  server.use(http.get(`${API_BASE_URL}/campus/today`, () => HttpResponse.json(body)));

describe("HomeDrops", () => {
  it("shows a skeleton, then the countdown, pooling counts and the batching label", async () => {
    serve(today());
    renderApp(<HomeDrops />);
    expect(screen.getByRole("status", { name: /loading/i })).toBeInTheDocument();
    expect(await screen.findByRole("region", { name: "Your drop" })).toBeInTheDocument();
    expect(screen.getByTestId("pooling-count")).toHaveTextContent("2 open rooms · 0 orders placed");
    expect(screen.getByTestId("needs-swiggy")).toHaveTextContent(
      "Requires Swiggy dispatch integration",
    );
    expect(screen.getByRole("link", { name: "Start a room" })).toHaveAttribute("href", "/drop/new");
    expect(screen.getByTestId("scooter-road")).toBeInTheDocument();
  });

  it("hides Start a room once orders are closed", async () => {
    serve(today({ my_drop: makeDrop({ phase: "locked" }) }));
    renderApp(<HomeDrops />);
    expect(await screen.findByText(/Orders are closed/)).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Start a room" })).toBeNull();
  });

  it("asks for a section when the user has no campus", async () => {
    serve(today({ campus: null, my_drop: null, drops: [] }));
    renderApp(<HomeDrops />);
    expect(await screen.findByText("Choose your section")).toBeInTheDocument();
  });

  it("says so when there is no break today", async () => {
    serve(today({ my_drop: null, drops: [], has_breaks_today: false }));
    renderApp(<HomeDrops />);
    expect(await screen.findByText("No break for your section today")).toBeInTheDocument();
  });

  it("shows an error with retry", async () => {
    server.use(http.get(`${API_BASE_URL}/campus/today`, () => problem("internal-error", 500)));
    renderApp(<HomeDrops />);
    expect(await screen.findByRole("button", { name: /try again/i })).toBeInTheDocument();
  });

  it("counts down to the cut-off from server times", () => {
    const drop = makeDrop();
    const now = Date.parse(drop.cutoff_at) - 754_000;
    renderApp(<DropTimeline drop={drop} nowMs={now} />);
    expect(screen.getByTestId("cutoff-countdown")).toHaveTextContent("12:34");
    expect(dropProgress(drop, Date.parse(drop.delivery_target))).toBe(1);
    expect(dropProgress(drop, Date.parse(drop.delivery_target) - 10 * 3_600_000)).toBe(0);
  });
});
