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

  it("shows the Fest placeholder without a session", () => {
    renderApp(<App />, "/fest");
    expect(screen.getByText("Coming in M3")).toBeInTheDocument();
    expect(screen.getByRole("navigation", { name: "Main" })).toBeInTheDocument();
  });
});
