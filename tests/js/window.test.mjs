/* Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
   Licensed under the MIT License. See LICENSE in the project root. */
/* What the Studio's window says about the model and the server: the page's own functions, taken from studio.html, with a stand-in for the page around
   them. The same in a browser: tools/swarm/check.js inside */
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";

const PAGE = readFileSync(new URL("../../devsquad/web/studio.html", import.meta.url), "utf8");
const own = name => {
  const found = PAGE.match(new RegExp(`^    (?:const ${name} = .*;$|(?:async )?function ${name}\\((?:.*\\}$|[^]*?^    \\}$))`, "m"));
  assert.ok(found, `studio.html has no ${name}`); return found[0];
};
const text = html => html.replace(/<[^>]*>/g, "");

/* The chat with Apex, and a server that answers /api/spawn like this */
function studio({ live = true, spawn = () => ({ status: 200, body: {} }) } = {}) {
  const said = [], nodes = [], log = [], rows = { ".chat-model": [{ textContent: "" }], ".chat-status": [{ textContent: "" }] }, statuses = [];
  const make = () => { const e = { style: {}, textContent: "", innerHTML: "", remove() { said.splice(said.indexOf(e), 1); } }; return e; };
  const thread = { appendChild: e => said.push(e) }, ids = { chatThread: thread, taskInput: make(), relayFeatureInput: make() };
  const w = {
    document: { getElementById: id => ids[id] ??= make(), createElement: make, querySelectorAll: which => rows[which] },
    window: { dispatchEvent() {} }, Event: class {}, setTimeout: f => { f(); return 0; }, clearTimeout() {}, console,
    fetch: async url => { statuses.push(rows[".chat-status"][0].textContent); const a = url === "/api/spawn" ? spawn() : null; if (!a) throw new TypeError("Failed to fetch"); return { ok: a.status === 200, status: a.status, json: async () => { if (a.body === null) throw new SyntaxError("cut"); return a.body; } }; },
    officeMetrics: { liveModel: "" }, hasLiveDaemon: live, hadLiveDaemon: live, selectedAgentId: "apex", AGENTS: { apex: { name: "Apex", state: "idle" } }, attachedFiles: new Set(),
    looks: 0, loadReviewTasks() { w.looks++; }, showTalk: () => thread, askStatus: async () => null, lookForDaemon() {}, escHtml: s => String(s), generatedFilesHtml: files => files ? ` [${Object.keys(files)}]` : "", runNoteHtml: () => "",
    RELAY_STAGES: ["apex"], relayStage: null, setRelayAgent: (id, state) => nodes.push(state), appendTermLog: (text, kind) => log.push(`${kind} ${text}`), OFFICE_SERVER_URL: "http://localhost:8088/", officeServerElsewhere: false,
  };
  vm.createContext(w);
  vm.runInContext(["modelText", "STATES", "statusOf", "showFacts", "giveTask", "updateWorkingCount", "setDaemonStatus", "sendTaskPrompt", "startFeatureRelay", "findOfficeServer", "notConnectedNote"].map(own).join("\n"), w);
  return {
    w, statuses, nodes, log, row: (which = "model") => rows[`.chat-${which}`][0].textContent, last: () => { const e = said.at(-1); return e.textContent || text(e.innerHTML).trim(); },
    ask: async () => { ids.taskInput.value = "Add a discount code"; await w.sendTaskPrompt(); },
    relay: async () => { ids.relayFeatureInput.value = "Add a discount code"; await w.startFeatureRelay(); return ids.relayStatusText.textContent; },
  };
}

test("the card names the model as soon as DevSquad answers, and stops when it's gone", () => {
  const s = studio({ live: false });
  s.w.setDaemonStatus(false); assert.equal(s.row(), "Not connected");
  s.w.officeMetrics.liveModel = "qwen2.5-coder:7b"; s.w.setDaemonStatus(true); assert.equal(s.row(), "qwen2.5-coder:7b");
  s.w.setDaemonStatus(false); assert.equal(s.row(), "Not connected", "a model that can't be asked isn't connected");
  s.w.setDaemonStatus(true); assert.equal(s.row(), "qwen2.5-coder:7b");
});
test("a server that names no model is still connected", () => { const s = studio({ live: false }); s.w.setDaemonStatus(true); assert.equal(s.row(), "Waiting"); });

test("the card says that the agent is working while it is", async () => {
  const s = studio(); s.w.setDaemonStatus(true); assert.equal(s.row("status"), "Idle"); await s.ask(); assert.equal(s.statuses.at(-1), "Working"); assert.equal(s.row("status"), "Idle");
});

test("a finished run is counted on the Review Desk's button at once", async () => {
  const s = studio(); await s.ask(); assert.equal(s.last(), "Done."); assert.equal(s.w.looks, 1); await s.relay(); assert.equal(s.w.looks, 2);
});

const CANT = "This server can't take tasks. Start DevSquad with devsquad up, without --fastapi.";
test("a server that can't take tasks says so, and not that it isn't running", async () => {
  const s = studio({ spawn: () => ({ status: 404, body: { detail: "Not Found" } }) });
  await s.ask(); assert.equal(s.last(), `Nothing ran. ${CANT}`);
  assert.equal(await s.relay(), `Nothing ran. ${CANT}`); assert.equal(s.last(), `Nothing ran. ${CANT}`);
});
test("a run that failed tells its own reason", async () => {
  const s = studio({ spawn: () => ({ status: 500, body: { success: false, error: "Ollama connection failed" } }) });
  await s.ask(); assert.equal(s.last(), "That didn't work. Ollama connection failed");
  assert.equal(await s.relay(), "That didn't work. Ollama connection failed"); assert.equal(s.last(), "That didn't work. Ollama connection failed"); assert.equal(s.nodes.at(-1), "failed");
  const page = studio({ spawn: () => ({ status: 502, body: null }) }); await page.ask(); assert.equal(page.last(), "That didn't work. The task failed.");
  await page.relay(); assert.equal(page.last(), "That didn't work. The task failed.", "an answer that isn't JSON is an answer too");
});
test("without a server the chat says that it isn't running", async () => {
  const s = studio({ live: false }); await s.ask(); assert.match(s.last(), /^Nothing ran\. The office server isn't running\./);
});
const NOTE = "2 files staged for review. The test never failed, even after a rewrite, so it doesn't prove the change works.";
test("a run that isn't proven is never just Done, and the chat gives the reason", async () => {
  const run = proven => ({ status: 200, body: { success: true, proven, run_note: proven ? "2 files staged for review. Proven: it failed before and passes now." : NOTE, artifacts: { "shop.py": "x" } } });
  let s = studio({ spawn: () => run(false) });
  await s.ask(); assert.equal(s.last(), `Not proven. ${NOTE} [shop.py]`);
  assert.equal(await s.relay(), `Not proven. ${NOTE}`); assert.equal(s.last(), `Relay finished: Add a discount code. Not proven. ${NOTE} [shop.py]`); assert.match(s.log.at(-1), /^warn /);
  s = studio({ spawn: () => run(true) });
  await s.ask(); assert.equal(s.last(), "Done. 2 files staged for review. Proven: it failed before and passes now. [shop.py]"); await s.relay(); assert.match(s.log.at(-1), /^success /); assert.equal(s.nodes.at(-1), "done");
});
test("when the connection breaks, nobody knows how the run ended, and nobody says that it failed", async () => {
  const said = "The connection broke before the answer came. If the run went on, you'll find it on the Review Desk. If DevSquad has stopped, start it again in your project with devsquad up.";
  for (const spawn of [() => null, () => ({ status: 200, body: null })]) {   // no answer, and half of one
    const s = studio({ spawn });
    await s.ask(); assert.equal(s.last(), said);
    assert.equal(await s.relay(), said); assert.equal(s.last(), said); assert.equal(s.nodes.at(-1), ""); assert.doesNotMatch(s.log.at(-1), /fail|error/i);
  }
});
