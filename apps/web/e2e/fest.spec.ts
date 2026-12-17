import { expect, test } from "@playwright/test";
import { checkScreen } from "./checks";
import { FestWorld } from "./fest-world";
import { MockApi } from "./mock-api";

const USER = { id: "aaaaaaaa-0000-4000-8000-000000000001", name: "Asha Rao" };

test("register, verify offline at the gate and hand over a food-court pre-order", async ({
  page,
  context,
}) => {
  const world = new FestWorld();
  const api = new MockApi(world).as(USER, { roles: ["volunteer", "marshal"] });
  await api.install(page);

  await page.goto("/fest");
  await expect(page.getByRole("note", { name: "Concept notice" })).toBeVisible();
  await expect(page.getByText("Opening ceremony (demo)")).toBeVisible();
  await expect(page.getByText("Needs Swiggy integration")).toBeVisible();
  await checkScreen(page);
  await page.getByRole("button", { name: "Register for a free pass" }).click();
  await page.getByRole("link", { name: "View your QR pass" }).click();
  await expect(page.getByTestId("short-code")).toHaveText("ABCD-2345");
  await expect(page.locator("svg", { hasText: "Your fest pass QR code" })).toBeVisible();
  await checkScreen(page);

  await page.getByRole("link", { name: "Back" }).click();
  await page.getByRole("link", { name: /Gate scanner/ }).click();
  await expect(page.getByTestId("scan-mode")).toContainText("Online");
  await expect(page.getByText(/Offline checking is not ready/)).toHaveCount(0);
  await checkScreen(page);

  await context.setOffline(true);
  await expect(page.getByTestId("scan-mode")).toContainText("Offline");
  const input = page.getByLabel("Pass code or QR text");
  const check = page.getByRole("button", { name: "Check pass" });
  await input.fill(world.qr);
  await check.click();
  await expect(page.getByTestId("verdict")).toContainText("Valid: Asha");
  await expect(page.getByTestId("queued")).toContainText("1 offline scan");
  await input.fill(world.qr);
  await check.click();
  await expect(page.getByTestId("verdict")).toContainText("Already scanned on this device");
  await input.fill(`${world.qr.slice(0, -6)}AAAAAA`);
  await check.click();
  await expect(page.getByTestId("verdict")).toContainText("Do not admit");
  await checkScreen(page);
  expect(world.verifications).toHaveLength(0);

  await context.setOffline(false);
  await expect(page.getByText("Synced 1 offline scan.")).toBeVisible();
  expect(world.verifications).toHaveLength(1);
  expect(world.verifications[0]).toMatchObject({ token: world.qr, check_in: true });
  expect(world.verifications[0]).toHaveProperty("scanned_at");

  await page.getByRole("link", { name: "Back" }).click();
  await page.getByRole("link", { name: /Food court Pre-order/ }).click();
  await expect(page.getByTestId("food-label")).toContainText("Not a Swiggy order");
  await page.getByRole("button", { name: "Add Masala dosa" }).click();
  await page.getByLabel("Pickup slot").selectOption({ index: 1 });
  await checkScreen(page);
  await page.getByRole("button", { name: /Review pre-order/ }).click();
  await page.getByRole("button", { name: "Place pre-order" }).click();
  await expect(page.getByTestId("placed-code")).toHaveText("4821");
  await expect(page.getByTestId("pickup-code")).toHaveText("4821");
  await expect(page.getByTestId("powered-by-swiggy")).toHaveCount(0);
  await checkScreen(page);

  await page.getByRole("link", { name: "Back" }).click();
  await page.getByRole("link", { name: /Fest pre-order queue/ }).click();
  await page.getByLabel("Pickup slot").selectOption({ index: 1 });
  await page.getByLabel("4-digit pickup code").fill("4821");
  await page.getByRole("button", { name: "Hand over" }).click();
  await expect(page.getByText("Handed over to Asha")).toBeVisible();
  await expect(page.getByTestId("queue-counts")).toContainText("1 collected");
  await checkScreen(page);
});

test("book a free table and a UPI event with a confirm step", async ({ page }) => {
  const world = new FestWorld();
  const api = new MockApi(world).as(USER, { swiggy: true });
  await api.install(page);

  await page.goto("/fest/around?tab=dineout");
  await page.getByLabel("Restaurant, cuisine or dish").fill("bistro");
  await page.getByRole("button", { name: "Find tables" }).click();
  await expect(page.getByTestId("powered-by-swiggy")).toBeVisible();
  await checkScreen(page);
  await page.getByRole("link", { name: /Demo Bistro/ }).click();
  await expect(page.getByText("In the Swiggy app", { exact: true })).toBeVisible();
  await checkScreen(page);
  await page.getByRole("button", { name: /Book Free table/ }).click();
  const dialog = page.getByRole("alertdialog");
  await expect(dialog.getByTestId("powered-by-swiggy")).toBeVisible();
  expect(world.tableBooks).toHaveLength(0);
  await checkScreen(page);
  await dialog.getByRole("button", { name: "Confirm booking" }).click();
  await expect(dialog.getByTestId("table-result")).toContainText("Table booked");
  expect(world.tableBooks).toHaveLength(1);
  expect(world.tableBooks[0]).toBeTruthy();
  await dialog.getByRole("button", { name: "Close" }).click();

  await page.getByRole("link", { name: "Back" }).click();
  await page.getByRole("button", { name: "Events" }).click();
  await page.getByRole("link", { name: /Demo Indie Night/ }).click();
  await expect(page.getByText("<b>Shown as text</b>")).toBeVisible();
  await page.getByRole("radio", { name: /General/ }).check();
  await checkScreen(page);
  await page.getByRole("button", { name: "Review booking" }).click();
  await expect(dialog.getByText("UPI, paid now")).toBeVisible();
  expect(world.eventOrders).toHaveLength(0);
  await checkScreen(page);
  await dialog.getByRole("button", { name: "Confirm and pay by UPI" }).click();

  await expect(page.getByText("Scan with any UPI app")).toBeVisible();
  await expect(page.getByTestId("powered-by-swiggy")).toBeVisible();
  await checkScreen(page);
  await expect(page.getByTestId("booking-status")).toHaveText("Confirmed", { timeout: 20_000 });
  expect(world.eventOrders).toHaveLength(1);

  await page.getByRole("link", { name: "Back" }).click();
  await expect(page.getByRole("heading", { name: "My bookings" })).toBeVisible();
  await expect(page.getByText("Demo Bistro")).toBeVisible();
  await expect(page.getByText("Demo Indie Night")).toBeVisible();
  await expect(page.getByTestId("powered-by-swiggy")).toBeVisible();
  await checkScreen(page);
});
