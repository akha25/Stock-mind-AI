import { expect, Page } from "@playwright/test";
import { execFileSync } from "node:child_process";
import path from "node:path";

export const PASSWORD = "E2e-strong-pass-1";

export function mailLink(to: string, subject: string): string {
  return execFileSync("python3", [path.resolve(__dirname, "../../scripts/mail_link.py"), to, subject, process.env.MAIL_DIR || "/tmp/mail"]).toString().trim();
}

export async function registerAndVerify(page: Page): Promise<string> {
  const email = `e2e-${Date.now()}-${Math.floor(Math.random() * 1e6)}@example.com`;
  await page.goto("/register");
  await page.getByLabel("Name").fill("E2E Tester");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel(/^Password/).fill(PASSWORD);
  await page.getByLabel("Confirm password").fill(PASSWORD);
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.getByText("Verify your email")).toBeVisible();
  await page.goto(mailLink(email, "confirm"));
  await page.waitForURL(/\/dashboard/);
  return email;
}

export async function login(page: Page, email: string) {
  await page.goto("/login");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.waitForURL(/\/dashboard/);
}
