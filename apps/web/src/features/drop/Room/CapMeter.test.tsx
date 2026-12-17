import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { CapMeter } from "./CapMeter";

const meter = (bp: number, total: number, onSplit?: () => void) =>
  render(<CapMeter itemsTotalPaise={total} capPaise={100000} ratioBp={bp} onSplit={onSplit} />);

describe("CapMeter", () => {
  it("is quiet below 80 %", () => {
    meter(7999, 79990);
    expect(screen.getByTestId("cap-meter")).toHaveAttribute("data-state", "ok");
    expect(screen.queryByText(/Close to the limit/)).toBeNull();
  });

  it("warns at exactly 80 %", () => {
    meter(8000, 80000);
    expect(screen.getByTestId("cap-meter")).toHaveAttribute("data-state", "warn");
    expect(screen.getByText(/Close to the limit/)).toBeInTheDocument();
  });

  it("only warns at exactly 100 %, and blocks above it", () => {
    const { unmount } = meter(10000, 100000);
    expect(screen.getByTestId("cap-meter")).toHaveAttribute("data-state", "warn");
    unmount();
    meter(10001, 100010);
    expect(screen.getByTestId("cap-meter")).toHaveAttribute("data-state", "blocked");
    expect(screen.getByText(/split into a second room/)).toBeInTheDocument();
    expect(screen.getByRole("meter")).toHaveAttribute("aria-valuenow", "100000");
  });

  it("offers the split only when blocked and allowed", async () => {
    const onSplit = vi.fn();
    meter(12000, 120000, onSplit);
    await userEvent.click(screen.getByRole("button", { name: "Split into a second room" }));
    expect(onSplit).toHaveBeenCalledOnce();
  });

  it("shows server money with Indian grouping", () => {
    meter(8200, 82000);
    expect(screen.getByRole("meter").parentElement).toHaveTextContent("₹820 of ₹1,000");
  });
});
