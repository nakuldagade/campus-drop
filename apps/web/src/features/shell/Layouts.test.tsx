import { screen } from "@testing-library/react";
import { Route, Routes } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { renderApp } from "@/test/render";
import { RootLayout } from "./Layouts";

// The real panel polls the API; a marker is enough to know whether it was mounted.
vi.mock("@/features/dev/CallPanel", () => ({
  CallPanel: () => <div>call panel mounted</div>,
}));

function renderRoot() {
  return renderApp(
    <Routes>
      <Route element={<RootLayout />}>
        <Route index element={<p>page</p>} />
      </Route>
    </Routes>,
  );
}

describe("RootLayout call panel", () => {
  afterEach(() => {
    vi.unstubAllEnvs();
  });

  it("is hidden by default, even in a dev build", () => {
    renderRoot();
    expect(screen.getByText("page")).toBeInTheDocument();
    expect(screen.queryByText("call panel mounted")).not.toBeInTheDocument();
  });

  it("is hidden for any value other than true", () => {
    vi.stubEnv("VITE_SHOW_CALL_PANEL", "1");
    renderRoot();
    expect(screen.queryByText("call panel mounted")).not.toBeInTheDocument();
  });

  it("shows when VITE_SHOW_CALL_PANEL is true in a dev build", () => {
    vi.stubEnv("VITE_SHOW_CALL_PANEL", "true");
    renderRoot();
    expect(screen.getByText("call panel mounted")).toBeInTheDocument();
  });

  it("stays hidden outside a dev build even when asked", () => {
    vi.stubEnv("VITE_SHOW_CALL_PANEL", "true");
    vi.stubEnv("DEV", false);
    renderRoot();
    expect(screen.queryByText("call panel mounted")).not.toBeInTheDocument();
  });
});
