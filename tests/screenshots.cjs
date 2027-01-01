// Takes the two README screenshots; run by tests/run.sh SHOTS_DIR in Playwright's image, with MiA
// running and the demo project of the tests open (one commit and one change not yet committed).
//   manager.png    the manager (http://localhost:8440)
//   workspace.png  the Workspace with the chat (http://localhost:8444)
const { chromium } = require("playwright");

const out = process.argv[2];

(async () => {
  const browser = await chromium.launch();

  const manager = await browser.newPage({ viewport: { width: 1100, height: 900 } });
  await manager.addInitScript(() => localStorage.setItem("mia-theme", "light"));
  await manager.goto("http://localhost:8440");
  await manager.waitForFunction(() => !document.getElementById("banner").textContent.includes("Loading"));
  await manager.screenshot({ path: `${out}/manager.png` });

  const workspace = await browser.newPage({ viewport: { width: 1400, height: 860 } });
  await workspace.goto("http://localhost:8444/?theme=light");
  await workspace.waitForFunction(() => document.body.innerText.includes("README.md"), null, { timeout: 30000 });
  await workspace.waitForTimeout(6000);  // the chat keeps a live connection open, so "idle" never comes
  await workspace.screenshot({ path: `${out}/workspace.png` });

  await browser.close();
  console.log(`screenshots saved in ${out}`);
})().catch((err) => { console.error(err); process.exit(1); });
