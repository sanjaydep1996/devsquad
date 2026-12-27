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
  const said = [], rows = { ".chat-model": [{ textContent: "" }], ".chat-status": [{ textContent: "" }] }, statuses = [];
  const make = () => { const e = { style: {}, textContent: "", innerHTML: "", remove() { said.splice(said.indexOf(e), 1); } }; return e; };
  const thread = { appendChild: e => said.push(e) }, ids = { chatThread: thread, taskInput: make(), relayFeatureInput: make() };
  const w = {
    document: { getElementById: id => ids[id] ??= make(), createElement: make, querySelectorAll: which => rows[which] },
    window: { dispatchEvent() {} }, Event: class {}, setTimeout: f => { f(); return 0; }, clearTimeout() {}, console,
    fetch: async url => { statuses.push(rows[".chat-status"][0].textContent); const a = url === "/api/spawn" ? spawn() : null; if (!a) throw new TypeError("Failed to fetch"); return { ok: a.status === 200, status: a.status, json: async () => { if (a.body === null) throw new SyntaxError("cut"); return a.body; } }; },
    officeMetrics: { liveModel: "" }, hasLiveDaemon: live, hadLiveDaemon: live, selectedAgentId: "apex", AGENTS: { apex: { name: "Apex", state: "idle" } }, attachedFiles: new Set(),
    looks: 0, loadReviewTasks() { w.looks++; }, showTalk: () => thread, askStatus: async () => null, lookForDaemon() {}, escHtml: s => String(s), generatedFilesHtml: () => "", runNoteHtml: () => "",
    RELAY_STAGES: ["apex"], relayStage: null, setRelayAgent() {}, appendTermLog() {}, OFFICE_SERVER_URL: "http://localhost:8088/", officeServerElsewhere: false,
  };
  vm.createContext(w);
  vm.runInContext(["modelText", "STATES", "statusOf", "showFacts", "NO_TASKS", "CUT_OFF", "updateWorkingCount", "setDaemonStatus", "sendTaskPrompt", "startFeatureRelay", "findOfficeServer", "notConnectedNote"].map(own).join("\n"), w);
  return {
    w, statuses, row: (which = "model") => rows[`.chat-${which}`][0].textContent, last: () => { const e = said.at(-1); return e.textContent || text(e.innerHTML); },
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
  assert.match(await s.relay(), /can't take tasks/); assert.ok(s.last().endsWith(CANT), s.last());
});
test("a run that failed tells its own reason", async () => {
  const s = studio({ spawn: () => ({ status: 500, body: { success: false, error: "Ollama connection failed" } }) });
  await s.ask(); assert.equal(s.last(), "That didn't work. Ollama connection failed");
});
test("without a server the chat says that it isn't running", async () => {
  const s = studio({ live: false }); await s.ask(); assert.match(s.last(), /^Nothing ran\. The office server isn't running\./);
});
test("when the connection breaks during a run, the chat doesn't say that nothing ran", async () => {
  const s = studio({ spawn: () => null }), said = /The connection broke before this was done\. If DevSquad has stopped, start it again in your project with devsquad up\./;
  await s.ask(); assert.match(s.last(), said); assert.doesNotMatch(s.last(), /Nothing ran|isn't running/);
  await s.relay(); assert.match(s.last(), said);
  const half = studio({ spawn: () => ({ status: 200, body: null }) }); await half.ask(); assert.match(half.last(), said, "half an answer isn't Done");
});
