import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { API_BASE_URL } from "@/lib/env";
import { makeEvent } from "@/test/m3";
import { CSRF, db, makeMe, server } from "@/test/msw";
import { renderApp } from "@/test/render";
import { ScannerPage } from "./ScannerPage";
import { syncQueue } from "./scan";
import { scanStore } from "./scanStore";

const A = (p: string) => `${API_BASE_URL}/${p}`;
const verified = {
  valid: true,
  reason: "ok",
  holder_first_name: "Asha",
  event_slug: "trinity-2027",
  checked_in_at: "2027-03-17T05:00:00Z",
  first_check_in: true,
};

beforeEach(() => {
  localStorage.clear();
  server.use(
    http.get(A("auth/csrf"), () => HttpResponse.json({ csrf_token: CSRF })),
    http.get(A("fest/events/trinity-2027"), () => HttpResponse.json(makeEvent())),
  );
});

describe("ScannerPage", () => {
  it("is for volunteers only", async () => {
    db.me = makeMe({ roles: [] });
    renderApp(<ScannerPage />);
    expect(await screen.findByText("Volunteers only")).toBeInTheDocument();
  });

  it("checks a typed code online and explains the missing camera", async () => {
    db.me = makeMe({ roles: ["volunteer"] as never });
    const bodies: unknown[] = [];
    server.use(
      http.post(A("fest/passes/verify"), async ({ request }) => {
        bodies.push(await request.json());
        return HttpResponse.json(verified);
      }),
    );
    renderApp(<ScannerPage />);
    expect(await screen.findByText(/can't scan with the camera/)).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Pass code or QR text"), "ABCD-2345");
    await userEvent.click(screen.getByRole("button", { name: "Check pass" }));
    expect(await screen.findByText("Valid: Asha")).toBeInTheDocument();
    expect(bodies).toEqual([{ short_code: "ABCD-2345", check_in: true }]);
  });
});

describe("offline queue", () => {
  const item = { token: "CDP1.a.b", scanned_at: "2027-03-17T05:00:00Z" };

  it("keeps scans when the server can't be reached", async () => {
    scanStore("trinity-2027").enqueue(item);
    server.use(http.post(A("fest/passes/verify"), () => HttpResponse.error()));
    expect(await syncQueue("trinity-2027")).toEqual({ sent: 0, rejected: [], left: 1 });
  });

  it("sends with the scan time, reports rejections and clears", async () => {
    scanStore("trinity-2027").enqueue(item);
    let body: unknown;
    server.use(
      http.post(A("fest/passes/verify"), async ({ request }) => {
        body = await request.json();
        return HttpResponse.json({ ...verified, valid: false, reason: "revoked" });
      }),
    );
    const report = await syncQueue("trinity-2027");
    expect(report).toEqual({ sent: 1, rejected: ["Asha: This pass was revoked."], left: 0 });
    expect(body).toEqual({ ...item, check_in: true });
  });
});
