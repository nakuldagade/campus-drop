import { expect, test } from "@playwright/test";
import { checkScreen } from "./checks";
import { DropWorld } from "./drop-world";
import { MockApi } from "./mock-api";

const HOST = { id: "aaaaaaaa-0000-4000-8000-000000000001", name: "Asha Rao" };

test("UPI: never shown as placed until Swiggy confirms the payment", async ({ page }) => {
  const world = new DropWorld();
  world.seedLockedRoom(HOST);
  await new MockApi(world).as(HOST, { swiggy: true }).install(page);

  await page.goto("/r/7K3QMD/checkout");
  await page.getByRole("checkbox").click();
  await page.getByRole("button", { name: "Sync cart" }).click();
  await page.getByRole("radio", { name: /UPI/ }).click();
  await page.getByRole("button", { name: "Review order" }).click();
  await page.getByRole("button", { name: "Place order and pay with UPI" }).click();

  await expect(page.getByTestId("order-title")).toHaveText("Waiting for payment");
  await expect(page.getByText("Waiting for your UPI payment.")).toBeVisible();
  await expect(page.getByRole("link", { name: /Open the payment page/ })).toBeVisible();
  await expect(page.getByTestId("pickup-code")).toHaveCount(0);
  await expect(page.getByText("Order placed with Swiggy")).toHaveCount(0);
  await checkScreen(page);
  expect(world.paymentChecks).toBe(1);

  // The second check, 5 s later as the server asked, reports the payment.
  await expect(page.getByTestId("order-title")).toHaveText("Order placed with Swiggy", {
    timeout: 12_000,
  });
  await expect(page.getByTestId("pickup-code")).toHaveText("4729");
  expect(world.paymentChecks).toBe(2);
  expect(world.placeCalls).toBe(1);
});
