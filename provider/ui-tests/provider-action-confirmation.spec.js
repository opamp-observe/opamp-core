/*
 * Copyright 2026 opamp.info
 * Licensed under the Apache License, Version 2.0 (the "License");
 * you may not use this file except in compliance with the License.
 * You may obtain a copy of the License at
 * http://www.apache.org/licenses/LICENSE-2.0
 *
 * Unless required by applicable law or agreed to in writing, software
 * distributed under the License is distributed on an "AS IS" BASIS,
 * WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 * See the License for the specific language governing permissions and
 * limitations under the License.
 */

import { expect, test } from "@playwright/test";

const CLIENT_ID = "abababababababababababababababab";
const CLIENT_PATH = `/api/clients/${CLIENT_ID}/commands`;

// Supply one client so the command buttons can be exercised without a running agent.
// page is the Playwright browser page used by the test.
async function mockClient(page) {
  await page.route(/\/api\/clients(?:\?.*)?$/, async route => {
    if (route.request().method() !== "GET") {
      await route.continue();
      return;
    }
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        clients: [{
          client_id: CLIENT_ID,
          agent_description: "",
          capabilities: ["Reports Status"],
          disconnected: false,
          events: [],
          last_communication: new Date().toISOString(),
          commands: [],
        }],
        total: 1,
        pending_approval_total: 0,
      }),
    });
  });
}

test("command confirmation stays in the app and buttons depress on press", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name !== "with-endpoints");

  let postedCommands = 0;
  page.on("dialog", dialog => {
    throw new Error(`Unexpected browser dialog: ${dialog.message()}`);
  });
  await mockClient(page);
  await page.route(CLIENT_PATH, async route => {
    postedCommands += 1;
    await route.fulfill({ status: 200, contentType: "application/json", body: "{}" });
  });

  await page.goto("/ui");
  await page.locator("#clientBody tr").first().click();
  await page.getByRole("button", { name: "Commands" }).click();
  const restartButton = page.getByRole("button", { name: /Restart Agent/ });

  await restartButton.hover();
  await page.mouse.down();
  await expect(restartButton).toHaveCSS("transform", "matrix(1, 0, 0, 1, 0, 2)");
  await page.mouse.up();

  const confirmation = page.getByRole("dialog", { name: "Confirm action" });
  await expect(confirmation).toBeVisible();
  await expect(confirmation).toContainText(CLIENT_ID);
  expect((await confirmation.boundingBox()).width).toBeLessThanOrEqual(440);
  await expect(page.locator("#cancelConfirmationBtn")).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(confirmation).toBeHidden();
  await expect(page.locator("#modal")).toHaveClass(/open/);
  expect(postedCommands).toBe(0);

  await restartButton.click();
  await page.locator("#cancelConfirmationBtn").click();
  expect(postedCommands).toBe(0);

  await restartButton.click();
  await page.locator("#acceptConfirmationBtn").click();
  await expect.poll(() => postedCommands).toBe(1);
  await expect(confirmation).toBeHidden();
});

test("client removal uses the app dialog after the context menu closes", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name !== "with-endpoints");

  let removedClientId = "";
  await mockClient(page);
  await page.route(`/api/clients/${CLIENT_ID}`, async route => {
    if (route.request().method() === "DELETE") {
      removedClientId = CLIENT_ID;
      await route.fulfill({ status: 200, contentType: "application/json", body: "{}" });
      return;
    }
    await route.continue();
  });

  await page.goto("/ui");
  await page.locator("#clientBody tr").first().click({ button: "right" });
  await page.locator("#removeClientBtn").click();
  const confirmation = page.getByRole("dialog", { name: "Confirm action" });
  await expect(confirmation).toContainText(CLIENT_ID);
  await page.locator("#acceptConfirmationBtn").click();
  await expect.poll(() => removedClientId).toBe(CLIENT_ID);
  await expect(confirmation).toBeHidden();
});

test("custom commands use the same app confirmation", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name !== "with-endpoints");

  let queuedPayload = null;
  await mockClient(page);
  await page.route(/\/api\/commands\/custom(?:\?.*)?$/, async route => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        commands: [{
          fqdn: "example.command",
          displayname: "Example Command",
          operation: "execute",
          schema: [],
          reported_by_client: true,
        }],
      }),
    });
  });
  await page.route(CLIENT_PATH, async route => {
    queuedPayload = route.request().postDataJSON();
    await route.fulfill({ status: 200, contentType: "application/json", body: "{}" });
  });

  await page.goto("/ui");
  await page.locator("#clientBody tr").first().click();
  await page.getByRole("button", { name: "Commands" }).click();
  await page.locator("#customCommandSelect").selectOption("example.command");
  await page.locator("#sendCustomCommandBtn").click();
  const confirmation = page.getByRole("dialog", { name: "Confirm action" });
  await expect(confirmation).toContainText("Example Command");
  await page.locator("#acceptConfirmationBtn").click();
  await expect.poll(() => queuedPayload).not.toBeNull();
  expect(queuedPayload.pairs).toContainEqual({ key: "classifier", value: "custom" });
});

test("issuing a new ID uses the app confirmation", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name !== "with-endpoints");

  let identifyRequests = 0;
  await mockClient(page);
  await page.route(`/api/clients/${CLIENT_ID}/identify`, async route => {
    identifyRequests += 1;
    await route.fulfill({ status: 200, contentType: "application/json", body: "{}" });
  });

  await page.goto("/ui");
  await page.locator("#clientBody tr").first().click();
  await page.getByRole("button", { name: "Commands" }).click();
  await page.getByRole("button", { name: /Issue New Unique ID/ }).click();
  const confirmation = page.getByRole("dialog", { name: "Confirm action" });
  await expect(confirmation).toContainText(CLIENT_ID);
  await page.locator("#acceptConfirmationBtn").click();
  await expect.poll(() => identifyRequests).toBe(1);
});
