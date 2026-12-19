import { render, screen } from "@testing-library/react";
import { Component, Suspense } from "react";
import type { ReactNode } from "react";
import { lazyPage, pageReload } from "./lazyPage";

function Hello() {
  return <p>hello page</p>;
}

class Boundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  render() {
    return this.state.failed ? <p>page failed</p> : this.props.children;
  }
}

function show(Page: React.ComponentType) {
  return render(
    <Boundary>
      <Suspense fallback={<p>loading</p>}>
        <Page />
      </Suspense>
    </Boundary>,
  );
}

const KEY = "chunk-reload-at";

/** A page whose chunk cannot be fetched. */
function missingChunk(message: string) {
  return lazyPage<"Hello", { Hello: typeof Hello }>(
    () => Promise.reject(new Error(message)),
    "Hello",
  );
}

beforeEach(() => {
  window.sessionStorage.clear();
  vi.spyOn(console, "error").mockImplementation(() => undefined); // React logs caught errors
});
afterEach(() => vi.restoreAllMocks());

describe("lazyPage", () => {
  it("shows the fallback, then the named export once the chunk loads", async () => {
    const Page = lazyPage(() => Promise.resolve({ Hello }), "Hello");
    show(Page);
    expect(screen.getByText("loading")).toBeInTheDocument();
    expect(await screen.findByText("hello page")).toBeInTheDocument();
  });

  it("clears the reload guard after a successful load", async () => {
    window.sessionStorage.setItem(KEY, String(Date.now() - 5_000));
    show(lazyPage(() => Promise.resolve({ Hello }), "Hello"));
    await screen.findByText("hello page");
    expect(window.sessionStorage.getItem(KEY)).toBeNull();
  });

  it("reloads once when the chunk is gone (a redeploy), and keeps the fallback meanwhile", async () => {
    const reload = vi.spyOn(pageReload, "now").mockImplementation(() => undefined);
    show(missingChunk("Failed to fetch dynamically imported module"));
    await vi.waitFor(() => expect(reload).toHaveBeenCalledTimes(1));
    expect(screen.getByText("loading")).toBeInTheDocument();
    expect(window.sessionStorage.getItem(KEY)).not.toBeNull();
  });

  it("does not reload in a loop: a second failure within 30 s shows the error", async () => {
    const reload = vi.spyOn(pageReload, "now").mockImplementation(() => undefined);
    window.sessionStorage.setItem(KEY, String(Date.now() - 2_000));
    show(missingChunk("chunk missing"));
    expect(await screen.findByText("page failed")).toBeInTheDocument();
    expect(reload).not.toHaveBeenCalled();
  });

  it("may reload again once the 30 s window has passed", async () => {
    const reload = vi.spyOn(pageReload, "now").mockImplementation(() => undefined);
    window.sessionStorage.setItem(KEY, String(Date.now() - 60_000));
    show(missingChunk("chunk missing"));
    await vi.waitFor(() => expect(reload).toHaveBeenCalledTimes(1));
  });
});
