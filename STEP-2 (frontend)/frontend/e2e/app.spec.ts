import { expect, test } from "@playwright/test";
import { login, registerAndVerify } from "./helpers";

test.describe.configure({ mode: "serial" });

test("protected routes redirect to login", async ({ page }) => {
  await page.goto("/portfolio");
  await expect(page).toHaveURL(/\/login\?next=%2Fportfolio/);
});

test("register → verify email → dashboard → logout → login", async ({ page }) => {
  const email = await registerAndVerify(page);
  await expect(page.getByRole("heading", { name: /Hello, E2E Tester/ })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Markets" })).toBeVisible();
  await page.getByRole("button", { name: "Account menu" }).click();
  await page.getByRole("button", { name: "Sign out" }).click();
  await page.waitForURL(/\/login/);
  await login(page, email);
});

test("stock page: real chart, intervals, overlays, technicals", async ({ page }) => {
  await registerAndVerify(page);
  await page.goto("/stocks/AAPL");
  await expect(page.getByRole("heading", { name: "AAPL" })).toBeVisible();
  await expect(page.getByText(/Real-time|Delayed|End-of-day/).first()).toBeVisible();
  await expect(page.locator("[data-testid=price-chart] canvas").first()).toBeVisible();
  await expect(page.getByText(/1day bars · twelvedata/)).toBeVisible();
  await page.getByRole("tab", { name: "1W" }).click();
  await expect(page.getByText(/1week bars/)).toBeVisible();
  await page.getByRole("button", { name: "BB" }).click();
  await expect(page.getByText("What the indicators say")).toBeVisible();
});

test("watchlist persists across logout/login; paper trade updates portfolio", async ({ page, isMobile }) => {
  const email = await registerAndVerify(page);
  await page.goto("/watchlists");
  await page.getByLabel("Symbol").fill("AAPL");
  await page.getByRole("button", { name: "Add" }).click();
  await expect(page.getByRole("link", { name: "AAPL" })).toBeVisible();
  await page.getByRole("button", { name: "Account menu" }).click();
  await page.getByRole("button", { name: "Sign out" }).click();
  await login(page, email);
  await page.goto("/watchlists");
  await expect(page.getByRole("link", { name: "AAPL" })).toBeVisible();

  await page.goto("/paper-trading");
  await page.getByRole("tab", { name: "$ US" }).click();
  await page.getByRole("button", { name: "Buy", exact: true }).click();
  await page.getByRole("button", { name: "Increase" }).click();
  await expect(page.getByText("Total debit")).toBeVisible();
  await page.getByRole("button", { name: "Place virtual buy order" }).click();
  await expect(page.getByText("Order filled (virtual).")).toBeVisible();
  await page.keyboard.press("Escape");
  await page.goto("/portfolio");
  await expect(page.getByRole("heading", { name: "Paper Portfolio (USD)" })).toBeVisible();
  await expect(page.getByRole("link", { name: "AAPL" }).first()).toBeVisible();
  if (!isMobile) await expect(page.getByText("Asset allocation").first()).toBeVisible();
});

test("predictions show validation vs baseline", async ({ page }) => {
  await registerAndVerify(page);
  await page.goto("/predictions?symbol=AAPL");
  await expect(page.getByText(/Ensemble forecast · AAPL/)).toBeVisible();
  await expect(page.getByText("Out-of-sample validation")).toBeVisible();
  await expect(page.getByText("Skill vs random walk")).toBeVisible();
  await page.getByRole("tab", { name: "30 sessions" }).click();
  await expect(page.getByText(/All models/)).toBeVisible();
});

test("backtest runs and is saved; alert can be created", async ({ page }) => {
  await registerAndVerify(page);
  await page.goto("/backtesting?symbol=AAPL");
  await page.getByRole("button", { name: "Run backtest" }).click();
  await expect(page.getByText("Equity curve")).toBeVisible({ timeout: 30_000 });
  await expect(page.getByText("Max drawdown")).toBeVisible();
  await page.goto("/alerts");
  await page.getByRole("button", { name: "New alert" }).click();
  await page.getByLabel("Symbol").fill("AAPL");
  await page.getByLabel("Threshold").fill("1");
  await page.getByRole("button", { name: "Create alert" }).click();
  await expect(page.getByText("price above 1.00")).toBeVisible();
});

test("every navigation link renders a page (no dead links)", async ({ page, isMobile }) => {
  await registerAndVerify(page);
  const routes = ["/dashboard", "/stocks/AAPL", "/predictions", "/screener", "/watchlists", "/paper-trading", "/portfolio", "/backtesting", "/alerts", "/assistant", "/settings"];
  for (const r of routes) {
    const resp = await page.goto(r);
    expect(resp?.status(), r).toBeLessThan(400);
    await expect(page.locator("h1").first(), r).toBeVisible();
    await expect(page.getByText("Application error")).toHaveCount(0);
  }
  if (isMobile) {
    await expect(page.getByRole("navigation", { name: "Quick" })).toBeVisible();
    await page.getByRole("button", { name: "Open menu" }).click();
    await expect(page.getByRole("complementary", { name: "Mobile navigation" })).toBeVisible();
  }
});

test("assistant answers with labelled facts, estimates, interpretation", async ({ page }) => {
  await registerAndVerify(page);
  await page.goto("/assistant?symbol=AAPL");
  await page.getByRole("button", { name: "What do the technical indicators suggest?" }).click();
  await expect(page.getByText("Rule-based interpretation").or(page.getByText("AI-generated interpretation"))).toBeVisible({ timeout: 30_000 });
  await expect(page.getByText("Facts", { exact: true })).toBeVisible();
  await expect(page.getByText("Estimates", { exact: true })).toBeVisible();
});
