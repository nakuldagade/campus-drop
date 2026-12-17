import { expect, test } from "@playwright/test";
import { checkScreen, rupees } from "./checks";
import { DropWorld } from "./drop-world";
import { MockApi } from "./mock-api";

const HOST = { id: "aaaaaaaa-0000-4000-8000-000000000001", name: "Asha Rao" };
const MEMBER = { id: "bbbbbbbb-0000-4000-8000-000000000002", name: "Ravi Shah" };
const MARSHAL = { id: "cccccccc-0000-4000-8000-000000000003", name: "Meera" };

test("host, member and marshal take a COD drop from room to handover", async ({
  page: host,
  browser,
}) => {
  test.setTimeout(120_000);
  const world = new DropWorld();
  await new MockApi(world).as(HOST, { swiggy: true }).install(host);
  const memberContext = await browser.newContext();
  const member = await memberContext.newPage();
  await new MockApi(world).as(MEMBER).install(member);

  // Home: countdown, pooling count, concept banner.
  await host.goto("/app");
  await expect(host.getByRole("region", { name: "Your drop" })).toBeVisible();
  await expect(host.getByTestId("pooling-count")).toContainText("0 open rooms");
  await expect(host.getByRole("note", { name: "Concept notice" })).toBeVisible();
  await checkScreen(host);

  // Create the room.
  await host.getByRole("link", { name: "Start a room" }).click();
  await host.getByRole("radio", { name: /College/ }).click();
  await host.getByLabel("Search restaurants").fill("wrap");
  await host.getByRole("button", { name: "Search", exact: true }).click();
  await expect(host.getByTestId("powered-by-swiggy")).toBeVisible();
  await host.getByRole("button", { name: "Select Fictional Wraps" }).click();
  await expect(host.getByRole("button", { name: "Create room" })).toBeDisabled();
  await host.getByRole("checkbox").click();
  await checkScreen(host);
  await host.getByRole("button", { name: "Create room" }).click();
  await expect(host.getByTestId("invite-code")).toHaveText("7K3QMD");

  // Member joins by link and fills the cart up to the cap.
  await member.goto("/r/7K3QMD");
  await member.getByRole("button", { name: "Join room" }).click();
  await member.getByRole("button", { name: "Add Paneer wrap" }).click();
  await expect(member.getByRole("button", { name: "Add Sold out roll" })).toBeDisabled();
  await expect(member.getByText(/Includes: Ghee Tawa Paratha/)).toBeVisible();
  await expect.poll(() => world.itemsTotal()).toBe(15000);

  // The member's line reaches the host by polling, and the host's add then succeeds.
  const hostCart = host.getByRole("region", { name: "Room cart" });
  await expect(hostCart).toContainText("Ravi Shah", { timeout: 8_000 });
  await expect(hostCart).toContainText("Paneer wrap", { timeout: 8_000 });
  await host.getByRole("button", { name: "Add Cheese dosa" }).click();
  await expect.poll(() => world.itemsTotal()).toBe(27000);

  const thali = member.getByRole("group", { name: "Quantity of Veg thali" });
  await member.getByRole("button", { name: "Add Veg thali" }).click();
  for (const n of [2, 3]) {
    await member.getByRole("button", { name: "Add one more Veg thali" }).click();
    await expect(thali).toContainText(String(n));
  }
  await expect(member.getByTestId("cap-meter")).toHaveAttribute("data-state", "warn");
  await member.getByRole("button", { name: "Add one more Veg thali" }).click();
  await expect(member.getByTestId("cap-meter")).toHaveAttribute("data-state", "blocked");
  await expect(member.getByRole("button", { name: "Split into a second room" })).toBeVisible();
  await checkScreen(member);
  await member.getByRole("button", { name: "Remove one Veg thali" }).click();
  await expect(thali).toContainText("2");
  await member.getByRole("button", { name: "Remove one Veg thali" }).click();
  await expect(thali).toContainText("1");
  await expect.poll(() => world.itemsTotal()).toBe(49000);

  // Lock, sync, suggested coupon, confirm.
  await expect(host.getByTestId("sticky-cart-bar")).toContainText(rupees(49000), {
    timeout: 8_000,
  });
  await host.getByRole("button", { name: "Lock room" }).click();
  await host.getByRole("alertdialog").getByRole("button", { name: "Lock room" }).click();
  await host.getByRole("link", { name: "Review and pay" }).click();
  await host.getByRole("checkbox").click();
  await host.getByRole("button", { name: "Sync cart" }).click();
  await expect(host.getByTestId("to-pay")).toHaveText(rupees(world.toPay()));
  await host.getByRole("button", { name: "Apply SWIGGYIT" }).click();
  await expect(host.getByTestId("suggested-coupon")).toContainText(
    "Suggested by Swiggy, not applied",
  );
  await expect(host.getByText(/applied, saving/)).toHaveCount(0);
  await expect(host.getByTestId("to-pay")).toHaveText(rupees(world.toPay()));
  await checkScreen(host);
  await host.getByRole("button", { name: "Review order" }).click();
  const sheet = host.getByRole("alertdialog", { name: "Review your order" });
  await expect(sheet.getByTestId("to-pay")).toHaveText(rupees(world.toPay()));
  await expect(sheet.getByTestId("powered-by-swiggy")).toBeVisible();
  await checkScreen(host);
  await sheet.getByRole("button", { name: "Place order (cash on delivery)" }).dblclick();

  // Placed: code, tracking, split.
  await expect(host.getByTestId("order-title")).toHaveText("Order placed with Swiggy");
  expect(world.placeCalls).toBe(1);
  await expect(host.getByTestId("pickup-code")).toHaveText("4729");
  await expect(host.getByTestId("swiggy-status")).toHaveText("Out for delivery");
  await expect(
    host.getByRole("region", { name: "Tracking" }).getByTestId("powered-by-swiggy"),
  ).toBeVisible();
  for (const s of world.shares()) {
    const row = host.getByTestId("split-entry").filter({ hasText: s.member.name });
    await expect(row).toContainText(rupees(s.due));
  }
  await checkScreen(host);

  await member.goto(new URL(host.url()).pathname);
  await expect(member.getByTestId("pickup-code")).toHaveText("4729");
  await member.getByRole("button", { name: "I've paid the host" }).click();
  await expect(member.getByText("Marked paid")).toBeVisible();
  await host.reload();
  await host.getByRole("button", { name: "Confirm received from Ravi Shah" }).click();
  await expect(host.getByTestId("split-entry").filter({ hasText: "Ravi Shah" })).toContainText(
    "Confirmed",
  );

  // Marshal hands over with the number pad.
  const marshalContext = await browser.newContext();
  const marshal = await marshalContext.newPage();
  await new MockApi(world).as(MARSHAL, { roles: ["marshal"] }).install(marshal);
  await marshal.goto("/marshal");
  await expect(marshal.getByTestId("queue-row")).toContainText("Asha");
  await checkScreen(marshal);
  for (const d of "4729") await marshal.getByRole("button", { name: d, exact: true }).click();
  await marshal.getByRole("button", { name: "Hand over" }).click();
  await expect(marshal.getByTestId("handover-ok")).toContainText("Asha");

  await memberContext.close();
  await marshalContext.close();
});

test("the countdown scooter stays still with reduced motion", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await new MockApi(new DropWorld()).as(HOST).install(page);
  await page.goto("/app");
  await expect(page.locator("[data-reduced-motion='true']")).toBeVisible();
});
