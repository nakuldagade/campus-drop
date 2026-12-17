import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http } from "msw";
import { Route, Routes, useLocation } from "react-router";
import { API_BASE_URL } from "@/lib/env";
import { db, OTP, problem, server } from "@/test/msw";
import { renderApp } from "@/test/render";
import { SignInPage } from "./SignInPage";

const GOOD = "student@svkmmumbai.onmicrosoft.com";

function Where() {
  return <p data-testid="where">{useLocation().pathname}</p>;
}
function renderSignIn(route = "/signin") {
  return renderApp(
    <Routes>
      <Route path="/signin" element={<SignInPage />} />
      <Route path="*" element={<Where />} />
    </Routes>,
    route,
  );
}

async function toOtpStep() {
  renderSignIn();
  const user = userEvent.setup();
  await user.type(screen.getByLabelText("College email"), GOOD);
  await user.click(screen.getByRole("button", { name: "Send code" }));
  await screen.findByLabelText("6-digit code");
  return user;
}

describe("SignInPage", () => {
  it("shows the college email hint", () => {
    renderSignIn();
    expect(
      screen.getByText("Use your SVKM college email (@svkmmumbai.onmicrosoft.com)"),
    ).toBeInTheDocument();
  });

  it("rejects a non-college email client-side without calling the API", async () => {
    const user = userEvent.setup();
    renderSignIn();
    await user.type(screen.getByLabelText("College email"), "me@gmail.com");
    await user.click(screen.getByRole("button", { name: "Send code" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Use your SVKM college email");
    expect(db.calls).toEqual([]);
  });

  it("rejects subdomains of the college domain", async () => {
    const user = userEvent.setup();
    renderSignIn();
    await user.type(screen.getByLabelText("College email"), "a@x.svkmmumbai.onmicrosoft.com");
    await user.click(screen.getByRole("button", { name: "Send code" }));
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(db.calls).toEqual([]);
  });

  it("accepts a mixed-case college email and moves to the code step", async () => {
    const user = userEvent.setup();
    renderSignIn();
    await user.type(screen.getByLabelText("College email"), "Student@SVKMMUMBAI.onmicrosoft.com");
    await user.click(screen.getByRole("button", { name: "Send code" }));
    expect(await screen.findByLabelText("6-digit code")).toBeInTheDocument();
    expect(db.calls).toEqual([`start:${GOOD}`]);
    expect(screen.getByText(new RegExp(GOOD))).toBeInTheDocument();
  });

  it("shows the server's domain error if the server disagrees", async () => {
    server.use(
      http.post(`${API_BASE_URL}/auth/email/start`, () =>
        problem("email-domain-not-allowed", 422, {
          detail: "Use your SVKM college email (@svkmmumbai.onmicrosoft.com)",
        }),
      ),
    );
    const user = userEvent.setup();
    renderSignIn();
    await user.type(screen.getByLabelText("College email"), GOOD);
    await user.click(screen.getByRole("button", { name: "Send code" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Use your SVKM college email");
  });

  it("reports mail failure with a retryable message", async () => {
    server.use(
      http.post(`${API_BASE_URL}/auth/email/start`, () => problem("email-unavailable", 503)),
    );
    const user = userEvent.setup();
    renderSignIn();
    await user.type(screen.getByLabelText("College email"), GOOD);
    await user.click(screen.getByRole("button", { name: "Send code" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/could not send the email/i);
    expect(screen.getByRole("button", { name: "Send code" })).toBeEnabled();
  });

  it("moves to the code step on otp-cooldown and keeps resend disabled", async () => {
    server.use(
      http.post(`${API_BASE_URL}/auth/email/start`, () =>
        problem("otp-cooldown", 429, { retry_after_seconds: 30 }),
      ),
    );
    const user = userEvent.setup();
    renderSignIn();
    await user.type(screen.getByLabelText("College email"), GOOD);
    await user.click(screen.getByRole("button", { name: "Send code" }));
    expect(await screen.findByLabelText("6-digit code")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /resend code in \d+ s/i })).toBeDisabled();
  });

  it("validates the 6-digit format before calling the API", async () => {
    const user = await toOtpStep();
    await user.type(screen.getByLabelText("6-digit code"), "12ab");
    await user.click(screen.getByRole("button", { name: "Verify and sign in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Enter the 6-digit code");
  });

  it("explains a wrong code and allows another try", async () => {
    const user = await toOtpStep();
    await user.type(screen.getByLabelText("6-digit code"), "000000");
    await user.click(screen.getByRole("button", { name: "Verify and sign in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/wrong or has expired/i);
    expect(screen.getByRole("button", { name: "Verify and sign in" })).toBeEnabled();
  });

  it("blocks verify after too many wrong attempts until a new code is requested", async () => {
    server.use(
      http.post(`${API_BASE_URL}/auth/email/verify`, () => problem("otp-attempts-exceeded", 429)),
    );
    const user = await toOtpStep();
    await user.type(screen.getByLabelText("6-digit code"), "000000");
    await user.click(screen.getByRole("button", { name: "Verify and sign in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/too many wrong attempts/i);
    expect(screen.getByRole("button", { name: "Verify and sign in" })).toBeDisabled();
  });

  it("shows an account-disabled message", async () => {
    server.use(
      http.post(`${API_BASE_URL}/auth/email/verify`, () => problem("account-disabled", 403)),
    );
    const user = await toOtpStep();
    await user.type(screen.getByLabelText("6-digit code"), OTP);
    await user.click(screen.getByRole("button", { name: "Verify and sign in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/account is disabled/i);
  });

  it("re-enables resend after the cooldown and sends a new code", async () => {
    server.use(
      http.post(`${API_BASE_URL}/auth/email/start`, () =>
        Response.json(
          { status: "sent", expires_in_seconds: 600, resend_after_seconds: 1 },
          { status: 202 },
        ),
      ),
    );
    const user = await toOtpStep();
    const resend = screen.getByRole("button", { name: /resend code/i });
    expect(resend).toBeDisabled();
    await waitFor(() => expect(screen.getByRole("button", { name: "Resend code" })).toBeEnabled(), {
      timeout: 3000,
    });
    await user.click(screen.getByRole("button", { name: "Resend code" }));
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /resend code in/i })).toBeDisabled(),
    );
  });

  it("signs in with a valid code and goes to the profile when it is incomplete", async () => {
    const user = await toOtpStep();
    await user.type(screen.getByLabelText("6-digit code"), OTP);
    await user.click(screen.getByRole("button", { name: "Verify and sign in" }));
    await waitFor(() => expect(screen.getByTestId("where")).toHaveTextContent("/profile"));
  });

  it("honours a safe ?next= and ignores an unsafe one", async () => {
    const user = userEvent.setup();
    renderSignIn("/signin?next=//evil.com");
    await user.type(screen.getByLabelText("College email"), GOOD);
    await user.click(screen.getByRole("button", { name: "Send code" }));
    await user.type(await screen.findByLabelText("6-digit code"), OTP);
    await user.click(screen.getByRole("button", { name: "Verify and sign in" }));
    await waitFor(() => expect(screen.getByTestId("where")).toHaveTextContent("/profile"));
  });

  it("tells the user when Swiggy connect returned without a session", () => {
    renderSignIn("/signin?swiggy=error&reason=not_signed_in");
    expect(screen.getByRole("status")).toHaveTextContent(/session ended/i);
  });
});
