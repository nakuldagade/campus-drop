import { screen, within } from "@testing-library/react";
import { renderApp } from "@/test/render";
import { LandingPage } from "./LandingPage";

describe("LandingPage", () => {
  it("has the hero, CTAs and the three modules", () => {
    renderApp(<LandingPage />);
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(
      "Lunch at the gate, on time.",
    );
    expect(screen.getByRole("link", { name: "Open the app" })).toHaveAttribute("href", "/app");
    expect(screen.getByRole("link", { name: "See how it works" })).toHaveAttribute("href", "#how");
    for (const m of ["Campus Drop", "Budget Copilot", "Fest Mode"]) {
      expect(screen.getByRole("heading", { level: 3, name: m })).toBeInTheDocument();
    }
    expect(screen.getByText("C1")).toBeInTheDocument();
    expect(screen.getByText("C3")).toBeInTheDocument();
  });

  it("lists exactly the three team members, with roles and no images", () => {
    renderApp(<LandingPage />);
    const team = screen.getByRole("region", { name: /team innoventors/i });
    const items = within(team)
      .getAllByRole("listitem")
      .map((li) => li.textContent);
    expect(items).toEqual([
      "Paridhi JainTeam leader",
      "Dhruv SanghaviMember",
      "Nakul DagadeMember",
    ]);
    expect(within(team).queryByRole("img")).not.toBeInTheDocument();
  });

  it("carries the concept disclaimer and makes no official or certified claims", () => {
    const { container } = renderApp(<LandingPage />);
    const text = container.textContent ?? "";
    expect(screen.getByRole("contentinfo")).toHaveTextContent(/not an official swiggy app/i);
    expect(text).not.toMatch(/certified|officially|official partner/i);
    expect(text.match(/official/gi)).toHaveLength(1);
  });

  it("states campus facts only as reported", () => {
    renderApp(<LandingPage />);
    const facts = screen.getByLabelText(/campus facts/i);
    expect(facts).toHaveTextContent("About 5,000");
    expect(facts).toHaveTextContent("3 gates");
  });
});
