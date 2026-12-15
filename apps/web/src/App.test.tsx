import { screen } from "@testing-library/react";
import App from "./App";
import { renderApp } from "./test/render";

describe("App", () => {
  it("shows the concept banner and the landing hero on /", () => {
    renderApp(<App />, "/");
    expect(screen.getByRole("note", { name: /concept notice/i })).toHaveTextContent(
      "Concept by Team INNOVENTORS for Swiggy Food for Thought 2.0. Not an official Swiggy app.",
    );
    expect(
      screen.getByRole("heading", { level: 1, name: "Lunch at the gate, on time." }),
    ).toBeInTheDocument();
  });

  it("redirects an anonymous visitor from /profile to sign-in", async () => {
    renderApp(<App />, "/profile");
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
    expect(screen.getByRole("note", { name: /concept notice/i })).toBeInTheDocument();
  });

  it("shows placeholders for Drop, Copilot and Fest without a session", () => {
    renderApp(<App />, "/copilot");
    expect(screen.getByText("Coming in M2")).toBeInTheDocument();
    expect(screen.getByRole("navigation", { name: "Main" })).toBeInTheDocument();
  });
});
