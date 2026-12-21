// T14 + X05. Run from the repo after packaging, without the engine or a web server.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const { execFileSync } = require("node:child_process");
const { chromium } = require("playwright");

async function main() {
  const replay = "out/a/replay.jsonl";
  const end = JSON.parse(fs.readFileSync(replay, "utf8").trimEnd().split("\n").pop());
  assert.equal(end.type, "RunEnd");
  assert.equal(end.payload.status, "COMPLETE");
  const runId = end.payload.run_id;
  fs.mkdirSync("out/preview", {recursive: true});
  const sim = execFileSync("powershell.exe", ["-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
    "scripts/open_simdis.ps1", "-Replay", replay, "-Capture", "out/preview", "-At", "840"],
    { encoding: "utf8", timeout: 90000 });
  assert(sim.includes("RunId " + runId + " / 19 platforms"));
  assert(fs.statSync("out/preview/simdis-840.png").size > 10000);
  const browser = await chromium.launch({channel: process.env.TULPAR_BROWSER || "chrome"});
  try {
    const ctx = await browser.newContext({offline: true, viewport: {width: 1440, height: 940}});
    const page = await ctx.newPage();
    page.setDefaultTimeout(5000);
    const errors = [], requests = [];
    page.on("pageerror", e => { errors.push(e.message); console.error(e); });
    page.on("request", req => requests.push(req.url()));
    const url = pathToFileURL(path.resolve("out/panel/replay_viewer.html")).href;
    await page.goto(url);
    const selectFile = (selector, file) => page.setInputFiles(selector, file);
    const text = selector => page.textContent(selector);
    const jump = n => page.locator("#plan-bookmarks button").nth(n - 1).click();
    const screenshot = async name => {
      if (["panel-k1", "panel-t15"].includes(name)) {
        await page.evaluate(() => window.scrollTo(0, 0));
        const box = await page.locator("#llr-value").boundingBox();
        assert(box && box.y >= 0 && box.y + box.height < page.viewportSize().height);
      }
      await page.screenshot({path: "out/preview/" + name + ".png", animations: "disabled"});
    };
    await selectFile("#file-input", replay);
    await page.waitForSelector("#trust-matrix td");
    assert((await text("#run-bar")).includes("RunId " + runId));
    assert.equal(await page.locator("#trust-matrix td").count(), 361);
    assert.equal(await page.locator("#topology .ring").count(), 19);
    console.log("T14 PASS · SIMDIS + file:// · " + runId);
    await selectFile("#manifest-input", "out/a/decision_digest.txt");
    await selectFile("#manifest-b", "out/b/decision_digest.txt");
    await page.waitForSelector("#ab-badge.equal");
    await jump(1);
    await screenshot("panel-k1");
    assert.equal(await text("#llr-value"), "-8832");
    assert.equal(await text("#claim-class"), "Refuted");
    assert.match(await text("#channel-list"), /Flagged → Limited/);
    assert.equal(await page.locator("#contributions li").count(), 5);
    await page.selectOption("#claim-select", "C2-contact7");
    await jump(2);
    assert.equal(await text("#llr-value"), "8832");
    assert.equal(await page.locator(".link.down").count(), 4);
    const ring = '.ring[data-subject="UAV-11"]';
    const state = selector => page.getAttribute(selector, "data-state");
    assert.equal(await state(ring), "Quarantined");
    const c = 'td[data-observer="UAV-9"][data-subject="UAV-11"]';
    assert.equal(await state(c), "Trusted");
    await page.selectOption("#local-observer", "UAV-9");
    assert.equal(await state(ring), "Trusted");
    await jump(3);
    assert.equal(await state(c), "Quarantined");
    assert.equal(await state(ring), "Quarantined");
    await page.selectOption("#local-observer", "UAV-1");
    assert.equal(await text("#llr-value"), "11776");
    assert.match(await text("#correction"), /8832 → 11776/);
    await jump(2);
    assert.equal(await text("#llr-value"), "8832");
    await page.locator("#trust-matrix").scrollIntoViewIfNeeded();
    await screenshot("panel-k2");
    await jump(5);
    assert.equal(await page.locator(".satcom.down").count(), 3);
    assert.equal(await page.locator("td.applied").count(), 7);
    assert.equal(await page.locator("td.rejected").count(), 6);
    await jump(6);
    await page.click("#step-fwd");
    assert.match(await text("#topology-legend"), /LSC Ret/);
    await page.locator("#command-table").scrollIntoViewIfNeeded();
    await screenshot("panel-k3");
    await page.selectOption("#type-filter", "RecordAccepted");
    assert.match(await text("#event-rows"), /ML-DSA-87 doğrulandı · [0-9a-f]{8}/);
    await selectFile("#manifest-b", "out/threshold/decision_digest.txt");
    await page.waitForSelector("#ab-badge.differ");
    await selectFile("#manifest-input", ["out/a/manifest.json", "out/b/manifest.json"]);
    await page.waitForSelector("#ab-badge.equal");
    await selectFile("#file-input", "out/threshold/replay.jsonl");
    await page.waitForFunction(() => document.querySelector("#claim-class").textContent === "Reported");
    assert.equal(await text("#llr-value"), "-8832");
    assert.match(await text("#thresholds"), /-9000/);
    assert(await page.isHidden("#ab-badge"));
    await jump(1);
    await screenshot("panel-t15");
    const ids = await page.locator("#local-observer option").allTextContents();
    assert.equal(ids.length, 19);
    for (const id of ids) {
      await page.selectOption("#local-observer", id);
      assert.equal(await text("#llr-value"), "-8832", id);
      assert.equal(await text("#claim-class"), "Reported", id);
    }
    console.log("T15 panel PASS · 19 observers");
    for (const broken of ["{", '{"seq":3}', "", Buffer.from([255])]) {
      await selectFile("#file-input", {name:"broken.jsonl", mimeType:"text/plain", buffer:Buffer.from(broken)});
      await page.waitForSelector("#problems:not([hidden])");
      assert.equal(await page.locator("#event-rows tr, #trust-matrix td, .ring").count(), 0);
      assert.equal(await text("#llr-value"), "—");
      await selectFile("#file-input", replay);
      await page.waitForSelector("#trust-matrix td");
    }
    assert.deepEqual(errors, []);
    assert.deepEqual(requests, [url]);
    console.log("X05 PASS · offline, 0 network requests, 4 invalid replays, reload OK");
  } finally { await browser.close(); }
}

main().catch(err => { console.error(err); process.exitCode = 1; });
