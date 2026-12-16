import { screen } from "@testing-library/react";
import { Route, Routes, useLocation } from "react-router";
import { db, makeMe } from "@/test/msw";
import { renderApp } from "@/test/render";
import { RequireAuth } from "./RequireAuth";

function SignInProbe() {
  const loc = useLocation();
  const next = new URLSearchParams(loc.search).get("next");
  return <p data-testid="next">{next}</p>;
}

function renderGuarded(route: string) {
  return renderApp(
    <Routes>
      <Route path="/signin" element={<SignInProbe />} />
      <Route element={<RequireAuth />}>
        <Route path="/profile" element={<p>secret page</p>} />
      </Route>
    </Routes>,
    route,
  );
}

describe("RequireAuth", () => {
  it("keeps the query string in ?next= when redirecting to sign-in", async () => {
    renderGuarded("/profile?swiggy=connected");
    expect(await screen.findByTestId("next")).toHaveTextContent("/profile?swiggy=connected");
  });

  it("renders the page when signed in", async () => {
    db.me = makeMe();
    renderGuarded("/profile?swiggy=connected");
    expect(await screen.findByText("secret page")).toBeInTheDocument();
  });
});
