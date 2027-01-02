import { test, expect, type Page } from "@playwright/test";

async function fits(page: Page) {
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBe(true);
}

test("review queue and upload work on a narrow screen", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await page.goto("/");
  await page.getByRole("tab", { name: /^Samples/ }).click();
  await page.getByRole("searchbox").fill("C01");
  await expect(
    page.getByRole("button", { name: "Use sample C01" }),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Use sample C02" }),
  ).toHaveCount(0);
  await fits(page);
  await page.getByRole("button", { name: "Use sample C01" }).click();
  await expect(page.getByText("statement.pdf", { exact: true })).toBeVisible();
  await expect(page.getByLabel("Applicant name")).toHaveValue("Ira Dev");
  await fits(page);
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: "New application" }).click();
  await page
    .locator("input[type=file]")
    .setInputFiles({
      name: "unexpected.txt",
      mimeType: "text/plain",
      buffer: Buffer.from("Invalid"),
    });
  await expect(page.getByRole("alert")).toContainText("PDF");
  await fits(page);
});

// Uses the real configured provider. Run against a disposable local database.
test("synthetic PDFs to source evidence, simulation, officer correction, replay and export", async ({
  page,
}) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await page.goto("/");
  await page.getByRole("tab", { name: /^Samples/ }).click();
  await page.getByRole("button", { name: "Use sample C01" }).click();
  await expect(page.getByText("salary.pdf", { exact: true })).toBeVisible();
  await page.getByRole("checkbox").check();
  await page.getByRole("button", { name: "Analyse case" }).click();
  await expect(page.getByRole("heading", { name: "Ira Dev" })).toBeVisible({
    timeout: 135_000,
  });
  await expect(page.locator(".verdict .decision")).toHaveText("Approve");
  await page.getByText("Monthly income", { exact: true }).click();
  await page.getByRole("button", { name: /View evidence/ }).click();
  await expect(page.locator(".highlight")).toBeVisible();
  await expect(page.locator(".excerpt")).toContainText(/68,?000/);
  await page.getByRole("button", { name: "Next source" }).click();
  await expect(page.locator(".excerpt")).toContainText("2 / 3");
  await page.getByRole("tab", { name: "Policy", exact: true }).click();
  await expect(page.locator(".finding")).toHaveCount(9);
  await page.getByRole("button", { name: "Simulate" }).click();
  await page.getByLabel("Principal (₹)").fill("950000");
  await page.getByLabel("Policy version").selectOption("2.0");
  await page.getByRole("button", { name: "Compare scenario" }).click();
  await expect(page.locator("dialog .changes")).toContainText("Reject");
  await page.getByRole("button", { name: "Close", exact: true }).click();
  await expect(page.locator(".verdict .decision")).toHaveText("Approve");

  await page.getByRole("tab", { name: "Transactions", exact: true }).click();
  await page
    .getByRole("button", { name: /Correct NACH EMI/ })
    .first()
    .click();
  await page.getByLabel(/New classification/).selectOption("uncertain");
  await page
    .getByLabel("Review reason")
    .fill("Confirm whether the debit represents an active loan.");
  await page.getByRole("button", { name: "Save and recalculate" }).click();
  await expect(page.locator(".saved-notice")).toContainText("Draft Approve → Refer.");
  await page.locator(".saved-notice").getByRole("button", { name: "View changes" }).click();
  await expect(page.locator(".history").first()).toContainText(
    "EMI → Uncertain",
  );
  await expect(page.locator(".verdict .decision")).toHaveText("Refer");
  await page.reload();
  await expect(page.locator(".verdict .decision")).toHaveText("Refer");
  await page.setViewportSize({ width: 375, height: 812 });
  await fits(page);
  await page.getByRole("tab", { name: "Transactions", exact: true }).click();
  await page
    .getByRole("button", { name: /Correct NACH EMI/ })
    .first()
    .click();
  await page.getByLabel(/New classification/).selectOption("emi");
  await page
    .getByLabel("Review reason")
    .fill("The statement explicitly identifies the car loan EMI.");
  await page.getByRole("button", { name: "Save and recalculate" }).click();
  await expect(page.locator(".verdict .decision")).toHaveText("Approve");
  await page.getByRole("tab", { name: "History", exact: true }).click();
  await expect(page.locator(".history")).toHaveCount(3);
  await fits(page);
  await page.getByRole("button", { name: "Decide", exact: true }).click();
  await expect(page.locator(".draft")).toContainText("Approve");
  const download = page.waitForEvent("download");
  await page.getByText("Download text").click();
  expect((await download).suggestedFilename()).toMatch(/-v3\.txt$/);
  await fits(page);
  expect(errors).toEqual([]);
});

test("Hindi scan requires each monetary field to be matched to the source", async ({
  page,
}) => {
  await page.goto("/");
  const button = (name: string | RegExp) =>
    page.getByRole("button", { name, exact: typeof name === "string" });
  await page.getByRole("tab", { name: /^Samples/ }).click();
  await button("Use sample C12").click();
  await expect(page.getByText("salary.pdf", { exact: true })).toBeVisible();
  await page.getByRole("checkbox").check();
  await button("Analyse case").click();
  await expect(page.locator(".verdict .decision")).toHaveText("Refer", {
    timeout: 135000,
  });
  for (const amount of ["62,000", "4,000", "58,000"]) {
    await page.getByRole("tab", { name: "Overview", exact: true }).click();
    await button(/Review scanned amounts/).click();
    await expect(page.locator(".highlight")).toBeVisible();
    await expect(page.locator(".excerpt")).toContainText(amount);
    await button("Verify amount").click();
    await page.getByRole("checkbox").check();
    await page
      .getByLabel("Review reason")
      .fill("Compared " + amount + " with the September payroll scan.");
    await button("Save and recalculate").click();
    await expect(page.locator(".verify-form")).toHaveCount(0);
  }
  await expect(page.locator(".verdict .decision")).toHaveText("Approve");
  await page.getByRole("tab", { name: "History", exact: true }).click();
  await expect(page.locator(".history")).toHaveCount(4);
});
