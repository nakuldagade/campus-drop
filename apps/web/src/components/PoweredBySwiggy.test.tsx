import { render, screen } from "@testing-library/react";
import { PoweredBySwiggy } from "./PoweredBySwiggy";

describe("PoweredBySwiggy", () => {
  it("renders the official asset, decorative, with the text as label", () => {
    const { container } = render(<PoweredBySwiggy />);
    expect(screen.getByText("Powered by Swiggy")).toBeInTheDocument();
    const img = container.querySelector("img")!;
    expect(img).toHaveAttribute("alt", "");
    // Vite inlines the small official SVG as a data URI; the bytes are the supplied file.
    expect(img.getAttribute("src")).toMatch(/swiggy-square\.svg|^data:image\/svg\+xml.*ff5200/);
    expect(img).toHaveAttribute("width", "32");
    expect(img).toHaveAttribute("height", "32");
    expect(screen.getByTestId("powered-by-swiggy")).toHaveClass("text-base", "gap-2", "p-2");
  });

  it("uses the 24 px / 14 px minimums when compact, never distorting the logo", () => {
    const { container } = render(<PoweredBySwiggy compact />);
    const img = container.querySelector("img")!;
    expect(img).toHaveAttribute("width", "24");
    expect(img).toHaveAttribute("height", "24");
    expect(screen.getByTestId("powered-by-swiggy")).toHaveClass("text-sm");
    expect(img.getAttribute("style")).not.toMatch(/filter|object-fit|transform/);
  });
});
