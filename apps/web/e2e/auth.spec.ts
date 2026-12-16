import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { GOOD_EMAIL, MockApi, OTP } from "./mock-api";

async function expectNoSeriousA11y(page: Page) {
  const { violations } = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
    .analyze();
  const blocking = violations.filter((v) => v.impact === "serious" || v.impact === "critical");
  expect(
    blocking.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`),
  ).toEqual([]);
}

async function expectNoHorizontalScroll(page: Page) {
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow).toBeLessThanOrEqual(0);
}

async function signIn(page: Page) {
  await page.goto("/signin");
  await page.getByLabel("College email").fill(GOOD_EMAIL);
  await page.getByRole("button", { name: "Send code" }).click();
  await page.getByLabel("6-digit code").fill(OTP);
  await page.getByRole("button", { name: "Verify and sign in" }).click();
}

let api: MockApi;
test.beforeEach(async ({ page }) => {
  api = new MockApi();
  await api.install(page);
});

test.describe("public pages", () => {
  test("landing shows the hero, the concept banner and the team, and is accessible", async ({
    page,
  }) => {
    await page.goto("/");
    await expect(page).toHaveTitle("Campus Drop · by INNOVENTORS");
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("Lunch at the gate, on time.");
    await expect(page.getByRole("note", { name: "Concept notice" })).toContainText(
      "Not an official Swiggy app",
    );
    for (const n of ["Paridhi Jain", "Nakul Dagade", "Dhruv Sanghavi"]) {
      await expect(page.getByText(n, { exact: true })).toBeVisible();
    }
    await expectNoHorizontalScroll(page);
    await expectNoSeriousA11y(page);
  });

  test("an anonymous visit to the profile goes to sign-in", async ({ page }) => {
    await page.goto("/profile");
    await expect(page).toHaveURL(/\/signin\?next=%2Fprofile/);
    await expect(page.getByRole("note", { name: "Concept notice" })).toBeVisible();
  });

  test("Coming soon tabs keep the concept banner and navigation", async ({ page }) => {
    await page.goto("/copilot");
    await expect(page.getByText("Coming in M2")).toBeVisible();
    await expect(page.getByRole("navigation", { name: "Main" })).toBeVisible();
    await expectNoSeriousA11y(page);
  });
});

test.describe("sign-in journey", () => {
  test("rejects a non-college email without a request", async ({ page }) => {
    await page.goto("/signin");
    await expectNoSeriousA11y(page);
    await page.getByLabel("College email").fill("me@gmail.com");
    await page.getByRole("button", { name: "Send code" }).click();
    await expect(page.getByRole("alert")).toContainText("Use your SVKM college email");
  });

  test("shows an error for a wrong code, then signs in with the right one", async ({ page }) => {
    await page.goto("/signin");
    await page.getByLabel("College email").fill(GOOD_EMAIL);
    await page.getByRole("button", { name: "Send code" }).click();
    await expect(page.getByLabel("6-digit code")).toBeVisible();
    await expect(page.getByRole("button", { name: /Resend code in/ })).toBeDisabled();
    await expectNoSeriousA11y(page);

    await page.getByLabel("6-digit code").fill("000000");
    await page.getByRole("button", { name: "Verify and sign in" }).click();
    await expect(page.getByRole("alert")).toContainText("wrong or has expired");

    await page.getByLabel("6-digit code").fill(OTP);
    await page.getByRole("button", { name: "Verify and sign in" }).click();
    await expect(page).toHaveURL(/\/profile$/);
    await expect(page.getByRole("heading", { name: "Profile" })).toBeVisible();
  });
});

test.describe("profile journey", () => {
  test("saves the profile and connects Swiggy", async ({ page }) => {
    await signIn(page);
    await expect(page.getByRole("form", { name: "Profile" })).toBeVisible();

    await page.getByLabel("Display name").fill("Asha Rao");
    await page.getByLabel("Section").selectOption({ label: "Demo Section A (DEMO-A) · Demo data" });
    await page.getByRole("radio", { name: "Vegetarian", exact: true }).check();
    await page.getByRole("button", { name: "Save profile" }).click();
    await expect(page.getByText("Saved.")).toBeVisible();
    await expect(page.getByRole("checkbox", { name: /Essential/ })).toBeDisabled();

    const card = page.getByRole("region", { name: "Swiggy connection" });
    await expect(card.getByText("Not connected")).toBeVisible();
    await expect(card.getByText("Powered by Swiggy")).toBeVisible();
    await expectNoHorizontalScroll(page);
    await expectNoSeriousA11y(page);

    await card.getByRole("button", { name: "Connect Swiggy" }).click();
    await expect(page.getByText("Swiggy connected.")).toBeVisible();
    await expect(page).toHaveURL(/\/profile$/); // callback params are cleaned
    await expect(card.getByText("Connected", { exact: true })).toBeVisible();
    await expect(card.getByText(/20 Dec 2026, 12:00 pm IST/)).toBeVisible();
    await expectNoSeriousA11y(page);

    await card.getByRole("button", { name: "Disconnect" }).click();
    await card.getByRole("button", { name: "Yes, disconnect" }).click();
    await expect(card.getByText("Not connected")).toBeVisible();
  });

  test("the delete-account dialog is accessible and closes with Escape", async ({ page }) => {
    await signIn(page);
    await page.getByRole("button", { name: "Delete account" }).click();
    const dialog = page.getByRole("alertdialog", { name: "Delete your account?" });
    await expect(dialog).toBeVisible();
    await expect(dialog.getByRole("button", { name: "Delete my account" })).toBeDisabled();
    await expectNoSeriousA11y(page);
    await page.keyboard.press("Escape");
    await expect(dialog).toBeHidden();
  });

  test("shows the reason when the Swiggy callback fails", async ({ page }) => {
    await signIn(page);
    await page.goto("/profile?swiggy=error&reason=access_denied");
    await expect(page.getByRole("alert").filter({ hasText: "chose not to allow" })).toBeVisible();
  });

  test("dev tools lists tools per server with the Swiggy badge", async ({ page }) => {
    api.swiggyConnected = true;
    await signIn(page);
    await page.goto("/dev/tools");
    await expect(page.getByRole("region", { name: "Food tools" })).toBeVisible();
    await expect(page.getByRole("region", { name: "Scenes tools" })).toBeVisible();
    await expect(page.getByText("Powered by Swiggy").first()).toBeVisible();
    await page.getByRole("searchbox", { name: "Search tools" }).fill("dineout");
    await expect(page.getByText("dineout_example_tool")).toBeVisible();
    await expect(page.getByText("food_example_tool")).toHaveCount(0);
    await expectNoSeriousA11y(page);
  });
});
