import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http } from "msw";
import { Route, Routes, useLocation } from "react-router";
import { navigation } from "@/lib/navigation";
import { API_BASE_URL } from "@/lib/env";
import { db, makeMe, problem, sections, server } from "@/test/msw";
import { renderApp } from "@/test/render";
import { RequireAuth } from "../auth/RequireAuth";
import { ProfilePage } from "./ProfilePage";

function Where() {
  return <p data-testid="where">{useLocation().pathname}</p>;
}
function renderProfile(route = "/profile") {
  return renderApp(
    <Routes>
      <Route element={<RequireAuth />}>
        <Route path="/profile" element={<ProfilePage />} />
      </Route>
      <Route path="*" element={<Where />} />
    </Routes>,
    route,
  );
}
const signedIn = (over = {}) => {
  db.me = makeMe(over);
};

describe("ProfilePage", () => {
  it("sends anonymous visitors to sign-in", async () => {
    renderProfile();
    await waitFor(() => expect(screen.getByTestId("where")).toHaveTextContent("/signin"));
  });

  it("shows a loading skeleton, then the form", async () => {
    signedIn();
    renderProfile();
    expect(screen.getByRole("status", { name: /loading/i })).toBeInTheDocument();
    expect(await screen.findByRole("form", { name: "Profile" })).toBeInTheDocument();
  });

  it("shows a retryable error when /me fails", async () => {
    server.use(http.get(`${API_BASE_URL}/me`, () => problem("internal-error", 500)));
    renderProfile();
    expect(await screen.findByRole("alert")).toHaveTextContent(
      /something went wrong|internal error/i,
    );
    expect(screen.getByRole("button", { name: /try again/i })).toBeInTheDocument();
  });

  it("labels demo sections and saves name, section, diet and analytics consent", async () => {
    signedIn();
    const user = userEvent.setup();
    renderProfile();
    const name = await screen.findByLabelText("Display name");
    await user.type(name, "  Asha Rao ");
    const select = await screen.findByLabelText("Section");
    expect(
      within(select).getByRole("option", { name: /Demo Section A.*Demo data/ }),
    ).toBeInTheDocument();
    await user.selectOptions(select, sections.sections[0]!.id);
    await user.click(screen.getByRole("radio", { name: "Jain" }));
    await user.click(screen.getByRole("checkbox", { name: "High-protein" }));
    await user.click(screen.getByRole("switch", { name: /Analytics/ }));
    await user.click(screen.getByRole("button", { name: "Save profile" }));

    expect(await screen.findByText("Saved.")).toBeInTheDocument();
    expect(db.patches).toEqual([
      {
        display_name: "Asha Rao",
        section_id: sections.sections[0]!.id,
        diet_preferences: ["jain", "high_protein"],
        consents: { analytics: true },
      },
    ]);
  });

  it("keeps essential consent on and not editable", async () => {
    signedIn();
    renderProfile();
    const essential = await screen.findByRole("checkbox", { name: /Essential/ });
    expect(essential).toBeChecked();
    expect(essential).toBeDisabled();
  });

  it("validates the display name before saving", async () => {
    signedIn();
    const user = userEvent.setup();
    renderProfile();
    await screen.findByLabelText("Display name");
    await user.click(screen.getByRole("button", { name: "Save profile" }));
    expect(await screen.findByText("Enter your name")).toBeInTheDocument();
    expect(db.patches).toEqual([]);
  });

  it("surfaces server validation errors on the field", async () => {
    signedIn({ display_name: "Asha" });
    server.use(
      http.patch(`${API_BASE_URL}/me`, () =>
        problem("validation-error", 422, {
          errors: [{ loc: ["body", "section_id"], msg: "Unknown section", type: "value_error" }],
        }),
      ),
    );
    const user = userEvent.setup();
    renderProfile();
    await user.selectOptions(await screen.findByLabelText("Section"), sections.sections[1]!.id);
    await user.click(screen.getByRole("button", { name: "Save profile" }));
    expect(await screen.findByText("Unknown section")).toBeInTheDocument();
  });

  it("offers a retry when sections fail to load", async () => {
    signedIn();
    server.use(http.get(`${API_BASE_URL}/campus/sections`, () => problem("internal-error", 500)));
    renderProfile();
    expect(await screen.findByText("Could not load sections")).toBeInTheDocument();
  });

  it("shows an empty state when there are no sections", async () => {
    signedIn();
    server.use(http.get(`${API_BASE_URL}/campus/sections`, () => Response.json({ sections: [] })));
    renderProfile();
    expect(await screen.findByText("No sections yet")).toBeInTheDocument();
  });
});

describe("Swiggy connection card", () => {
  it("offers Connect when not connected, and navigates to the returned URL", async () => {
    signedIn();
    const assign = vi.spyOn(navigation, "assign").mockImplementation(() => undefined);
    const user = userEvent.setup();
    renderProfile();
    const card = await screen.findByRole("region", { name: "Swiggy connection" });
    expect(await within(card).findByText("Not connected")).toBeInTheDocument();
    expect(within(card).getByText("Powered by Swiggy")).toBeInTheDocument();
    await user.click(within(card).getByRole("button", { name: "Connect Swiggy" }));
    await waitFor(() =>
      expect(assign).toHaveBeenCalledWith("https://auth.example.test/authorize?state=abc"),
    );
    expect(db.calls).toContain("connect:/profile");
    assign.mockRestore();
  });

  it("shows Connected with the expiry in IST", async () => {
    signedIn({ swiggy_connected: true });
    db.swiggy = {
      connected: true,
      connected_at: "2026-12-15T06:30:00Z",
      expires_at: "2026-12-20T06:30:00Z",
      scope: "mcp:tools",
    };
    renderProfile();
    const card = await screen.findByRole("region", { name: "Swiggy connection" });
    expect(await within(card).findByText("Connected")).toBeInTheDocument();
    expect(within(card).getByText(/20 Dec 2026, 12:00 pm IST/)).toBeInTheDocument();
  });

  it("disconnects after confirmation", async () => {
    signedIn({ swiggy_connected: true });
    db.swiggy = {
      connected: true,
      connected_at: "2026-12-15T06:30:00Z",
      expires_at: "2026-12-20T06:30:00Z",
      scope: null,
    };
    const user = userEvent.setup();
    renderProfile();
    const card = await screen.findByRole("region", { name: "Swiggy connection" });
    await user.click(await within(card).findByRole("button", { name: "Disconnect" }));
    await user.click(within(card).getByRole("button", { name: "Yes, disconnect" }));
    expect(await within(card).findByText("Not connected")).toBeInTheDocument();
  });

  it("warns when upstream revocation could not be confirmed", async () => {
    signedIn({ swiggy_connected: true });
    db.upstreamRevoked = false;
    db.swiggy = {
      connected: true,
      connected_at: "2026-12-15T06:30:00Z",
      expires_at: "2026-12-20T06:30:00Z",
      scope: null,
    };
    const user = userEvent.setup();
    renderProfile();
    const card = await screen.findByRole("region", { name: "Swiggy connection" });
    await user.click(await within(card).findByRole("button", { name: "Disconnect" }));
    await user.click(within(card).getByRole("button", { name: "Yes, disconnect" }));
    expect(await within(card).findByText(/could not confirm revocation/i)).toBeInTheDocument();
  });

  it("shows an error with retry if status fails", async () => {
    signedIn();
    server.use(http.get(`${API_BASE_URL}/swiggy/status`, () => problem("internal-error", 500)));
    renderProfile();
    const card = await screen.findByRole("region", { name: "Swiggy connection" });
    expect(await within(card).findByRole("button", { name: /try again/i })).toBeInTheDocument();
  });

  it("shows a success banner on the callback return and cleans the URL", async () => {
    signedIn({ swiggy_connected: true });
    db.swiggy = {
      connected: true,
      connected_at: "2026-12-15T06:30:00Z",
      expires_at: "2026-12-20T06:30:00Z",
      scope: null,
    };
    renderProfile("/profile?swiggy=connected");
    expect(await screen.findByText("Swiggy connected.")).toBeInTheDocument();
  });

  it.each([
    ["access_denied", /chose not to allow/i],
    ["state_expired", /expired/i],
    ["state_invalid", /not valid/i],
    ["exchange_failed", /did not accept/i],
    ["upstream_unavailable", /not reachable/i],
  ])("explains the failure reason %s", async (reason, copy) => {
    signedIn();
    renderProfile(`/profile?swiggy=error&reason=${reason}`);
    expect(await screen.findByText(copy, { selector: "p[role=alert]" })).toBeInTheDocument();
  });
});

describe("data controls", () => {
  it("exports the user's data as a download with the server's filename", async () => {
    signedIn();
    const click = vi
      .spyOn(HTMLAnchorElement.prototype, "click")
      .mockImplementation(() => undefined);
    URL.createObjectURL = vi.fn(() => "blob:x");
    URL.revokeObjectURL = vi.fn();
    const user = userEvent.setup();
    renderProfile();
    await user.click(await screen.findByRole("button", { name: "Export my data" }));
    await waitFor(() => expect(click).toHaveBeenCalled());
    expect(URL.createObjectURL).toHaveBeenCalled();
    click.mockRestore();
  });

  it("shows an error when export is rate-limited", async () => {
    signedIn();
    server.use(
      http.get(`${API_BASE_URL}/me/export`, () =>
        problem("rate-limited", 429, { retry_after_seconds: 600 }),
      ),
    );
    const user = userEvent.setup();
    renderProfile();
    await user.click(await screen.findByRole("button", { name: "Export my data" }));
    expect(await screen.findByText(/up to 5 times an hour/i)).toBeInTheDocument();
  });

  it("requires typing the email before the account can be deleted", async () => {
    signedIn();
    const user = userEvent.setup();
    renderProfile();
    await user.click(await screen.findByRole("button", { name: "Delete account" }));
    const dialog = screen.getByRole("alertdialog", { name: "Delete your account?" });
    const confirm = within(dialog).getByRole("button", { name: "Delete my account" });
    expect(confirm).toBeDisabled();
    await user.type(
      within(dialog).getByLabelText("Your email"),
      "student@svkmmumbai.onmicrosoft.com",
    );
    expect(confirm).toBeEnabled();
    await user.click(confirm);
    await waitFor(() => expect(db.calls).toContain("delete-me"));
    await waitFor(() => expect(screen.getByTestId("where")).toHaveTextContent("/"));
  });

  it("closes the delete dialog with Escape without deleting", async () => {
    signedIn();
    const user = userEvent.setup();
    renderProfile();
    await user.click(await screen.findByRole("button", { name: "Delete account" }));
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
    expect(db.calls).not.toContain("delete-me");
  });

  it("signs out", async () => {
    signedIn();
    const user = userEvent.setup();
    renderProfile();
    await user.click(await screen.findByRole("button", { name: "Sign out" }));
    await waitFor(() => expect(db.me).toBeNull());
  });
});
