import { render, screen } from "@testing-library/react";
import { Money } from "./Money";

describe("Money", () => {
  it.each([
    [0, "₹0"],
    [50250, "₹502.50"],
    [100000, "₹1,000"],
    [12500000, "₹1,25,000"],
    [-3000, "-₹30"],
  ])("renders %i paise as %s", (paise, text) => {
    render(<Money paise={paise} />);
    expect(screen.getByText(text)).toHaveAttribute("data-money", String(paise));
  });

  it("refuses non-integer paise instead of guessing", () => {
    expect(() => render(<Money paise={10.5} />)).toThrow(/integer paise/);
  });
});
