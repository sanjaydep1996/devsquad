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
function studio({ live = true, spawn = () => ({ status: 200, body: {} }), status = () => null, notes = false } = {}) {
  const said = [], nodes = [], log = [], rows = { ".chat-model": [{ textContent: "" }], ".chat-status": [{ textContent: "" }] }, statuses = [];
  const make = () => { const e = { style: {}, textContent: "", innerHTML: "", remove() { said.splice(said.indexOf(e), 1); } }; return e; };
  const thread = { appendChild: e => said.push(e) }, ids = { chatThread: thread, taskInput: make(), relayFeatureInput: make() };
  const w = {
    document: { getElementById: id => ids[id] ??= make(), createElement: make, querySelectorAll: which => rows[which] },
    window: { dispatchEvent() {} }, Event: class {}, setTimeout: f => { f(); return 0; }, clearTimeout() {}, console,
    fetch: async url => { statuses.push(rows[".chat-status"][0].textContent); const a = url === "/api/spawn" ? spawn() : url === "/api/status" ? status() : null; if (!a) throw new TypeError("Failed to fetch"); return { ok: a.status === 200, status: a.status, json: async () => { if (a.body === null) throw new SyntaxError("cut"); return a.body; } }; },
    officeMetrics: { liveModel: "" }, hasLiveDaemon: live, hadLiveDaemon: live, selectedAgentId: "apex", AGENTS: { apex: { name: "Apex", state: "idle" } }, attachedFiles: new Set(),
    location: { reload() { w.reloads++; } }, reloads: 0, connectSSE() {}, loadReviewTasks() {},
    looks: 0, staged() { w.looks++; }, showTalk: () => thread, askStatus: async () => null, lookForDaemon() {}, escHtml: s => String(s), generatedFilesHtml: files => files ? ` [${Object.keys(files)}]` : "", runNoteHtml: () => "",
    RELAY_STAGES: ["apex"], relayStage: null, setRelayAgent: (id, state) => nodes.push(state), appendTermLog: (text, kind) => log.push(`${kind} ${text}`), OFFICE_SERVER_URL: "http://localhost:8088/", officeServerElsewhere: false,
  };
  vm.createContext(w);
  vm.runInContext((PAGE.match(/^    let projectMark = .*;.*$/m)?.[0] || "") + "\n" + ["modelText", "STATES", "statusOf", "showFacts", "giveTask", "updateWorkingCount", "askModel", "askDaemon", "nameModel", "relayReady", ...(notes ? ["runNoteHtml"] : []), "setDaemonStatus", "sendTaskPrompt", "startFeatureRelay", "findOfficeServer", "notConnectedNote"].map(own).join("\n"), w);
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

const CANT = "This server takes no tasks from the chat. Start DevSquad with devsquad up, without --fastapi.";
test("a server that takes no tasks from the chat says so, and not that it isn't running", async () => {
  const s = studio({ spawn: () => ({ status: 404, body: { detail: "Not Found" } }) });
  await s.ask(); assert.equal(s.last(), `Nothing ran. ${CANT}`);
  assert.equal(await s.relay(), `Nothing ran. ${CANT}`); assert.equal(s.last(), `Nothing ran. ${CANT}`); assert.equal(s.nodes.at(-1), "", "nobody failed: nobody worked"); assert.doesNotMatch(s.log.at(-1), /^error /);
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

/* DevSquad chooses its model again for every run, so what the window says about it has to follow */
const NOTHING_USABLE = "Ollama is running, but it has no model on this computer that can write code. Download one with: ollama pull qwen2.5-coder:7b";
test("the window follows the model that DevSquad has now", async () => {
  let now = { status: "online", provider: "template", model: "template-offline", note: NOTHING_USABLE };
  const s = studio({ status: () => now && { status: 200, body: now } }); s.w.setDaemonStatus(true);
  assert.equal(await s.w.askModel(), true); assert.equal(s.row(), "template-offline");
  assert.equal(s.w.relayReady(), `Connected in template mode. You'll get free example files, not AI. ${NOTHING_USABLE}`);
  now = { ...now, provider: "ollama", model: "qwen2.5:3b", note: "" };
  await s.w.askModel(); assert.equal(s.row(), "qwen2.5:3b"); assert.equal(s.w.relayReady(), "Connected. This runs qwen2.5:3b on your computer. It's free.");
  now = { ...now, model: "llama3:8b", note: "Ollama doesn't have the model llama3:8b. Download it with: ollama pull llama3:8b" };
  await s.w.askModel(); assert.equal(s.w.relayReady(), now.note, "a model that isn't there can't run anything");
  now = null; assert.equal(await s.w.askModel(), false); assert.equal(s.row(), "llama3:8b");
});
test("another project behind the same address: the window loads itself again, and nothing goes to that one before", async () => {
  let now = { model: "qwen2.5:3b", project: "a1" }; const s = studio({ status: () => now && { status: 200, body: now } });
  await s.w.askDaemon(); assert.equal(s.w.hasLiveDaemon, true); assert.equal(s.w.reloads, 0);
  now = null; await s.w.askDaemon(); assert.equal(s.w.hasLiveDaemon, false);
  now = { model: "llama3:8b", project: "a1" }; await s.w.askDaemon(); assert.deepEqual([s.w.hasLiveDaemon, s.w.reloads, s.row()], [true, 0, "llama3:8b"], "the same one, started again");
  now = { model: "llama3:8b" }; await s.w.askDaemon(); assert.equal(s.w.reloads, 0, "an older DevSquad doesn't say which one it is");
  now = { model: "llama3:8b", project: "b2" }; s.w.setDaemonStatus(false); await s.w.askDaemon(); assert.deepEqual([s.w.hasLiveDaemon, s.w.reloads], [false, 1]);
});
test("without a note, template mode says what helps", async () => {
  const s = studio({ status: () => ({ status: 200, body: { model: "template-offline", note: "" } }) }); s.w.setDaemonStatus(true); await s.w.askModel();
  assert.equal(s.w.relayReady(), "Connected in template mode. You'll get free example files, not AI. For free real AI, install Ollama.");
});
test("the chat names the model that wrote it, or why there was none", async () => {
  const run = ai => ({ status: 200, body: { success: true, proven: true, run_note: "", ...ai } });
  let s = studio({ notes: true, spawn: () => run({ provider: "ollama", model: "qwen2.5:3b", note: "" }) }); await s.ask(); assert.match(s.last(), /Written by qwen2\.5:3b on your computer\. It's free\.$/);
  s = studio({ notes: true, spawn: () => run({ provider: "template", model: "template-offline", note: NOTHING_USABLE }) }); await s.ask();
  assert.ok(s.last().endsWith(`Template mode: this is example output, not AI. ${NOTHING_USABLE}`), s.last());
});

/* The Review Desk, with these changes waiting. An answer to /api/task comes at once, or when the test lets it */
function reviewDesk({ tasks = [], list = () => ({ status: 200, body: tasks }), slow = false, live = true } = {}) {
  const ids = {}, asked = [], waiting = [], questions = [], sent = [], get = id => ids[id] ??= { style: { display: "none" }, textContent: "", innerHTML: "", querySelector: () => null };
  let cards = [], html = "";
  Object.defineProperty(get("reviewTaskList"), "innerHTML", { get: () => html, set(to) {   // its cards, as far as the page touches them
    html = to; cards = [...to.matchAll(/<button[^>]*data-task="([^"]*)"/g)].map(([, task]) => ({ dataset: { task }, on: {}, setAttribute(k, v) { this.on[k] = v; }, removeAttribute(k) { delete this.on[k]; } }));
  } });
  const w = {
    document: { getElementById: get, querySelectorAll: () => cards, querySelector: () => null }, console, hadLiveDaemon: live, swarmDesk: null, swarmFrame: null, escHtml: s => String(s ?? ""),
    confirm: q => { questions.push(q); return true; }, alert() {},
    fetch: async (url, how) => {
      if (how?.method === "POST") { sent.push([url, how.body]); return { ok: true, status: 200, json: async () => ({ success: true }) }; }
      if (url === "/api/tasks") { const a = list(); return { ok: a.status === 200, status: a.status, json: async () => a.body }; }
      const id = decodeURIComponent(url.split("id=")[1]), t = tasks.find(t => t.task_id === id); asked.push(id);
      const body = { diffs: [], ...t }; if (slow) await new Promise(f => waiting.push([id, f]));   // as it was when it was asked for
      return { ok: !!t, status: t ? 200 : 404, json: async () => body };
    },
  };
  vm.createContext(w);
  vm.runInContext(["currentReviewTaskId", "reviewTask", "noReviewDesk"].map(n => PAGE.match(new RegExp(`^    let ${n} = .*;.*$`, "m"))?.[0] || "").join("\n") + "\n" +
    ["openReviewDesk", "closeReviewDesk", "loadReviewTasks", "selectReviewTask", "sayNoReviewDesk", "markReviewTask", "staged", "reviewStatusBadge", "applyTask", "rerunFreshReview"].map(own).join("\n"), w);
  const settle = async () => { for (let i = 0; i < 30; i++) await null; };
  return {
    w, asked, questions, sent, settle, html: () => get("reviewTaskDetail").innerHTML, shown: () => text(get("reviewTaskDetail").innerHTML), marked: () => cards.filter(c => c.on["aria-current"] === "true").map(c => c.dataset.task), list: () => text(html),
    open: async id => { w.openReviewDesk(id); await settle(); }, answer: async id => { waiting.splice(waiting.findIndex(x => x[0] === id), 1)[0][1](); await settle(); },
  };
}
const change = (task_id, goal, more = {}) => ({ task_id, goal, status: "tested_green", proven: true, diff_count: 1, git_branch: "", ...more });
test("the desk opens the change it's told to, and marks it in the list", async () => {
  const s = reviewDesk({ tasks: [change("task-a", "Double from the shell"), change("task-b", "Make it triple")] });
  await s.w.loadReviewTasks(); await s.settle(); await s.open("task-b"); assert.match(s.shown(), /Make it triple/); assert.deepEqual(s.marked(), ["task-b"]);
  s.w.closeReviewDesk(); await s.open(); assert.match(s.shown(), /Make it triple/, "without a word it keeps the one that was read"); assert.deepEqual(s.marked(), ["task-b"]);
});
test("opening the desk always loads the change again", async () => {
  const run = change("task-a", "Make it triple", { status: "staged", proven: false }), s = reviewDesk({ tasks: [run] });
  await s.w.loadReviewTasks(); await s.settle(); assert.match(s.shown(), /Status: staged/);
  run.status = "unproven"; await s.open(); assert.match(s.shown(), /Status: unproven/);
  assert.match(PAGE, /onclick="openReviewDesk\(\)"[^>]*>Refresh</, "and so does Refresh");
});
test("a slow answer about one change never covers the one that was chosen after it", async () => {
  const s = reviewDesk({ tasks: [change("task-a", "Double from the shell"), change("task-b", "Make it triple")], slow: true });
  s.w.openReviewDesk("task-a"); await s.settle(); s.w.selectReviewTask("task-b"); await s.settle(); await s.answer("task-b"); await s.answer("task-a");
  assert.match(s.shown(), /Make it triple/); assert.doesNotMatch(s.shown(), /Double/);
});
test("the desk opens with the change that this window just made, but takes nobody away from another one", async () => {
  const tasks = [change("task-a", "Double from the shell")], s = reviewDesk({ tasks }); await s.w.loadReviewTasks(); await s.settle();
  tasks.push(change("task-b", "Make it triple")); s.w.staged("task-b"); await s.settle(); await s.open(); assert.match(s.shown(), /Make it triple/);
  tasks.push(change("task-c", "Halve it")); s.w.staged("task-c"); await s.settle(); assert.match(s.shown(), /Make it triple/); assert.deepEqual(s.marked(), ["task-b"]); assert.match(s.list(), /Halve it/);
});
test("a server without a Review Desk says so, and how to look at the change", async () => {
  const none = () => ({ status: 404, body: { detail: "Not Found" } }), say = id => `This server has no Review Desk. Look at the change in a terminal, in your project's folder: devsquad review${id}. Or start DevSquad with devsquad up, without --fastapi.`;
  for (const slow of [false, true]) {   // whichever of the two answers comes first
    let s = reviewDesk({ list: none, slow }); await s.open("task-b"); if (slow) await s.answer("task-b"); assert.equal(s.shown().trim(), say(" task-b"));
    s = reviewDesk({ list: none, slow }); await s.open(); assert.equal(s.shown().trim(), say("")); assert.equal(s.list(), "");
  }
  const demo = reviewDesk({ list: none, live: false }); await demo.open(); assert.equal(demo.shown(), "", "the demo has no DevSquad to start");
  const gone = reviewDesk({ tasks: [change("task-a", "Double")] }); await gone.open("task-b"); assert.match(gone.shown(), /Failed to load task: Task not found/);
});
test("a run that hasn't finished, or never will, has no Apply button", async () => {
  const s = reviewDesk({ tasks: [change("task-a", "Going on", { status: "staged", unfinished: true }), change("task-b", "Never tested", { status: "staged", unfinished: false })] });
  await s.open("task-a"); assert.match(s.html(), /<button[^>]*primary" hidden onclick="applyTask/); await s.open("task-b"); assert.match(s.html(), /<button[^>]*primary"  onclick="applyTask/);
  assert.match(PAGE, /\.action-pill-btn\[hidden\] \{ display: none; \}/, "the button's own display would win over the word hidden");
});
test("the question before Apply names the task in the person's words", async () => {
  const s = reviewDesk({ tasks: [change("task-a", "Make it\n  triple"), change("task-b", "x".repeat(400))] }); await s.open("task-a"); await s.w.applyTask("task-a", "tested_green");
  assert.equal(s.questions[0], 'Apply "Make it triple" (task-a) to your project? You can roll it back afterwards.');
  await s.settle(); await s.w.applyTask("task-a", "unproven"); assert.match(s.questions[1], /^Nothing proves that "Make it triple" \(task-a\) works: /);
  await s.settle(); await s.w.applyTask("task-a", "tested_red"); assert.match(s.questions[2], /^The test suite still fails with "Make it triple" \(task-a\)\. /);
  await s.open("task-b"); await s.w.applyTask("task-b", "tested_green"); assert.ok(s.questions[3].length < 220 && s.questions[3].includes("…"), s.questions[3]);
});
test("the ways to the desk that know the change say which one", async () => {
  assert.doesNotMatch(PAGE, /setTimeout\(\(\) => selectReviewTask/);
  const ways = [...PAGE.matchAll(/closeWorkshop\(\); openReviewDesk\(([^)]*)\)/g)]; assert.equal(ways.length, 2); for (const [, id] of ways) assert.equal(id, "this.dataset.task");
  assert.match(own("launchBugSwarm"), /openReviewDesk\(data\.task_id\)/); assert.match(own("giveTask"), /staged\(data\?\.task_id\)/); assert.match(own("wsAssign"), /staged\(r\.data\.task_id\)/);
});

test("a replay names no model when the run recorded none", () => {
  const code = own("renderReplayStep"); assert.match(code, /step\.model \|\| "not recorded"/); assert.match(code, /Provider: \$\{step\.provider \|\| "not recorded"\}/);
});

/* The terminal. The real xterm was tried by hand; this is what it writes, whom it's connected to, and which keys it sends */
const PROMPT = "$ ", keys = { left: "\x1b[D", up: "\x1b[A", home: "\x1bOH", remove: "\x1b[3~", altB: "\x1bb", tab: "\t" };
function terminal({ socket = false } = {}) {
  const t = { out: "", asked: [], sockets: [], focus: 0, cleared: 0, watched: null, ids: {} }, el = () => ({ style: {}, textContent: "", value: "", focus() {}, offsetWidth: 800, innerHTML: "" });
  const w = {
    window: {}, console, isTermOpen: false, selectedAgentId: "apex", hasLiveDaemon: true, location: { protocol: "http:", host: "localhost:8080" }, document: { getElementById: id => t.ids[id] ??= el() }, appendTermLog() {},
    ResizeObserver: class { constructor(f) { t.watched = f; } observe() {} }, fetch: async (url, how) => { const { command } = JSON.parse(how.body); t.asked.push(command); return { ok: true, json: async () => ({ ok: true, output: `ran ${command}` }) }; },
    WebSocket: class { static OPEN = 1; constructor(url) { this.readyState = 0; this.sent = []; this.url = url; t.sockets.push(this); setTimeout(() => { if (this.gone) return; if (socket) { this.readyState = 1; this.onopen?.(); this.onmessage?.({ data: `hello from the server\r\n${PROMPT}` }); } else { this.readyState = 3; this.onclose?.(); } }, 5); }
      send(x) { this.sent.push(x); } close() { this.gone = true; this.readyState = 3; } },
  };
  w.window.Terminal = class { loadAddon() {} open() {} write(x) { t.out += x; } writeln(x) { t.out += `${x}\n`; } onData(f) { t.type = f; } focus() { t.focus++; } clear() { t.cleared++; } };
  w.window.FitAddon = { FitAddon: class { fit() { t.fits = (t.fits || 0) + 1; } } };
  vm.createContext(w);
  vm.runInContext("let xtermInstance = null, xtermFitAddon = null, termSocket = null, termReady = Promise.resolve(), termWith = '', activeTermCmdBuffer = '', termAgentId = 'apex';" +
    ["toggleTerminal", "clearTermLogs", "openTerminalSidecar", "initXtermTerminal", "greetTerminal", "connectTerminalWebSocket", "KEY_CODES", "handleLocalTerminalInput", "sendTerminalCommand", "writeTermPrompt", "runTerminalCommandExecution"].map(own).join("\n"), w);
  t.w = w; t.later = (ms = 25) => new Promise(f => setTimeout(f, ms)); t.plain = () => t.out.replace(/\x1b\[[0-9;]*m/g, ""); return t;
}
test("keys that aren't letters never get into the command", async () => {
  const t = terminal(); t.w.openTerminalSidecar("apex"); await t.later();
  for (const k of ["g", "i", keys.left, "t", keys.up, keys.home, " sta", keys.remove, "tus", keys.altB, keys.tab, "x", "\x7f", "\r"]) t.type(k);
  await t.later(); assert.deepEqual(t.asked, ["git status"]); assert.match(t.plain(), /\$ git statusx\x08 \x08\nran git status\n/);
});
test("Ctrl+C drops what was typed", async () => {
  const t = terminal(); t.w.openTerminalSidecar("apex"); await t.later(); for (const k of ["devsquad bl", "\x03", "help", "\r"]) t.type(k);
  await t.later(); assert.deepEqual(t.asked, ["help"]); assert.match(t.plain(), /devsquad bl\^C\napex@devsquad:~\$ help\n/);
});
test("a server without a terminal of its own: one greeting, and a button runs its command there", async () => {
  const t = terminal(); t.w.openTerminalSidecar("apex"); await t.later(); assert.equal(t.plain().split("DEVSQUAD TERMINAL").length, 2); assert.ok(t.plain().endsWith("apex@devsquad:~$ "));
  t.w.sendTerminalCommand("git status"); await t.later(); assert.deepEqual(t.asked, ["git status"]); assert.equal(t.sockets.length, 1, "nothing to connect again"); assert.doesNotMatch(t.out, /Switched/);
  assert.ok(t.plain().endsWith("apex@devsquad:~$ git status\nran git status\napex@devsquad:~$ "), t.plain());
});
test("a server with one greets by itself, and a button's command goes through it, also when it's the first thing", async () => {
  const t = terminal({ socket: true }); t.w.sendTerminalCommand("pytest"); await t.later();
  assert.equal(t.out, `hello from the server\r\n${PROMPT}`); assert.deepEqual([t.sockets.length, t.sockets[0].sent, t.asked], [1, ["pytest\r"], []]);
  t.w.sendTerminalCommand("git status"); t.type("h"); await t.later(); assert.deepEqual([t.sockets.length, t.sockets[0].sent], [1, ["pytest\r", "git status\r", "h"]]);
});
test("another agent's terminal is another session, and the old one is over", async () => {
  const t = terminal({ socket: true }); t.w.openTerminalSidecar("apex"); await t.later(); t.w.openTerminalSidecar("gamma_qa"); await t.later();
  assert.deepEqual(t.sockets.map(s => [s.url.split("/").at(-1), !!s.gone]), [["apex", true], ["gamma_qa", false]]); assert.match(t.plain(), /\[Now with GAMMA_QA\]/);
  t.sockets[1].readyState = 3; t.sockets[1].onclose?.(); t.out = ""; t.w.sendTerminalCommand("help"); await t.later(); assert.equal(t.sockets.length, 3, "a connection that broke is made again"); assert.deepEqual(t.sockets[2].sent, ["help\r"]);
});
test("Clear clears what's on show, the keyboard is where the text is, and the text fits", async () => {
  const t = terminal(); t.w.openTerminalSidecar("apex"); await t.later(); assert.equal(t.focus, 1); assert.equal(t.ids.termInputRow.style.display, "none");
  t.w.clearTermLogs(); assert.equal(t.cleared, 1); t.w.toggleTerminal(); assert.equal(t.focus, 1); t.w.toggleTerminal(); assert.equal(t.focus, 2);
  const n = t.fits || 0; t.watched(); assert.equal(t.fits, n + 1); t.ids.xtermContainer.offsetWidth = 0; t.watched(); assert.equal(t.fits, n + 1, "nothing to fit into while it's closed");
});
test("without the terminal's own code the plain one works as before", () => {
  const t = terminal(); delete t.w.window.Terminal; t.w.openTerminalSidecar("apex"); assert.notEqual(t.ids.termInputRow?.style.display, "none"); t.w.clearTermLogs(); assert.equal(t.ids.termLogs.innerHTML, "");
});
