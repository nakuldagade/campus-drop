import { expect, test } from "@playwright/test";
import { checkScreen, rupees } from "./checks";
import { CopilotWorld, ROOM_CODE } from "./copilot-world";
import { MockApi } from "./mock-api";

const USER = { id: "aaaaaaaa-0000-4000-8000-000000000001", name: "Asha Rao" };

test("a Jain week stays within budget, one meal is swapped and a lunch joins a drop", async ({
  page,
}) => {
  const world = new CopilotWorld();
  const api = new MockApi(world).as(USER, { swiggy: true });
  api.me.diet_preferences = ["jain"];
  await api.install(page);

  await page.goto("/copilot");
  await expect(page.getByRole("note", { name: "Concept notice" })).toBeVisible();
  await expect(page.getByText(/No plan yet/)).toBeVisible();
  await expect(page.getByLabel("Diet", { exact: true })).toHaveValue("jain");
  await page.getByLabel("Weekly budget (₹)").fill("1200");
  await page.getByRole("radio", { name: /College/ }).click();
  await checkScreen(page);
  await page.getByRole("button", { name: "Build my week" }).click();

  const week = page.getByRole("region", { name: "Your week" });
  await expect(week.getByTestId("plan-item")).toHaveCount(5);
  await expect(week.getByTestId("powered-by-swiggy")).toBeVisible();
  await expect(week.getByText(/Delivery fees and taxes are added at checkout/)).toBeVisible();
  await expect(
    week.getByText("Likely Jain-friendly · confirm with restaurant").first(),
  ).toBeVisible();
  expect(world.budget).toBe(120000);
  expect(world.total()).toBeLessThanOrEqual(world.budget);

  // Every rendered price is one the API returned.
  const onlyApiAmounts = async () => {
    const shown = await week
      .locator("[data-money]")
      .evaluateAll((els) =>
        els.map((e) => ({ paise: Number(e.getAttribute("data-money")), text: e.textContent })),
      );
    for (const s of shown) {
      expect(world.amounts()).toContain(s.paise);
      expect(s.text).toBe(rupees(s.paise));
    }
  };
  await onlyApiAmounts();
  await checkScreen(page);

  await page.getByRole("button", { name: "Swap Tuesday lunch" }).click();
  await expect(week.getByText("Jain khichdi")).toBeVisible();
  await expect(week.getByTestId("spend-meter")).toContainText(rupees(world.total()));
  await onlyApiAmounts();

  await page.getByRole("button", { name: "Add Monday lunch to my drop" }).click();
  const dialog = page.getByRole("alertdialog");
  await dialog.getByRole("button", { name: "Add to drop" }).click();
  await expect(dialog.getByRole("button", { name: "Create room and add" })).toBeDisabled();
  await dialog.getByRole("checkbox").click();
  await checkScreen(page);
  await dialog.getByRole("button", { name: "Create room and add" }).click();
  await expect(page.getByRole("link", { name: `Open room ${ROOM_CODE}` })).toHaveAttribute(
    "href",
    `/r/${ROOM_CODE}`,
  );
  expect(new Set(world.scheduleKeys).size).toBe(2);
});
