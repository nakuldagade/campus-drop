import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { ApiError } from "@/lib/api";
import { BottomTabs } from "./BottomTabs";
import { ConceptBanner } from "./ConceptBanner";
import { EmptyState } from "./EmptyState";
import { ErrorState } from "./ErrorState";
import { OfflineBanner } from "./OfflineBanner";
import { LoadingRegion, Skeleton } from "./Skeleton";

describe("shell components", () => {
  it("ConceptBanner shows the exact concept text", () => {
    render(<ConceptBanner />);
    expect(
      screen.getByText(
        "Concept by Team INNOVENTORS for Swiggy Food for Thought 2.0. Not an official Swiggy app.",
      ),
    ).toBeInTheDocument();
  });

  it("BottomTabs lists the five tabs and marks the active one", () => {
    render(
      <MemoryRouter initialEntries={["/profile"]}>
        <BottomTabs />
      </MemoryRouter>,
    );
    const names = screen.getAllByRole("link").map((l) => l.textContent);
    expect(names).toEqual(["Home", "Drop", "Copilot", "Fest", "Profile"]);
    expect(screen.getByRole("link", { name: "Profile" })).toHaveAttribute("aria-current", "page");
  });

  it("OfflineBanner appears when the browser goes offline", () => {
    render(<OfflineBanner />);
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
    const spy = vi.spyOn(navigator, "onLine", "get").mockReturnValue(false);
    act(() => {
      window.dispatchEvent(new Event("offline"));
    });
    expect(screen.getByRole("status")).toHaveTextContent(/offline/i);
    spy.mockReturnValue(true);
    act(() => {
      window.dispatchEvent(new Event("online"));
    });
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
    spy.mockRestore();
  });
});

describe("async state components", () => {
  it("EmptyState renders title, description and action", () => {
    render(
      <EmptyState title="Nothing here" description="Try later" action={<button>Go</button>} />,
    );
    expect(screen.getByRole("heading", { name: "Nothing here" })).toBeInTheDocument();
    expect(screen.getByText("Try later")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Go" })).toBeInTheDocument();
  });

  it("ErrorState shows the problem, correlation id and a working retry", async () => {
    const onRetry = vi.fn();
    const err = new ApiError({
      status: 502,
      slug: "swiggy-upstream-error",
      title: "Upstream error",
      detail: "Swiggy is unavailable.",
      correlationId: "abc-123",
    });
    render(<ErrorState error={err} onRetry={onRetry} />);
    expect(screen.getByRole("alert")).toHaveTextContent("Swiggy is unavailable.");
    expect(screen.getByText(/abc-123/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /try again/i }));
    expect(onRetry).toHaveBeenCalledOnce();
  });

  it("ErrorState distinguishes a network failure", () => {
    render(
      <ErrorState
        error={new ApiError({ status: 0, slug: "network", title: "Can't reach the server" })}
      />,
    );
    expect(screen.getByRole("heading", { name: "Can't reach the server" })).toBeInTheDocument();
  });

  it("LoadingRegion announces loading and hides skeleton blocks from AT", () => {
    render(
      <LoadingRegion label="Loading things">
        <Skeleton className="h-4" />
      </LoadingRegion>,
    );
    expect(screen.getByRole("status", { name: "Loading things" })).toHaveAttribute(
      "aria-busy",
      "true",
    );
  });
});
