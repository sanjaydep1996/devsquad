/* Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
   Licensed under the MIT License. See LICENSE in the project root. */
/* The Swarm in the Studio's window: the page's own code, taken from studio.html, with a stand-in for the page around it. The office here falls asleep when the
   test says so, because the real one needs a moment too. What it looks like is checked in a browser: tools/swarm/check.js inside */
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";

const PAGE = readFileSync(new URL("../../devsquad/web/studio.html", import.meta.url), "utf8");
const CODE = PAGE.match(/<script>\s*\/\/ ---- The Swarm ----[^]*?<\/script>/)?.[0].replace(/<\/?script>/g, "") || "";
const settle = async () => { for (let i = 0; i < 20; i++) await null; };

function studio({ office = true, live = true, answer = () => 200, page = "ready" } = {}) {
  const log = [], ids = {}, listeners = {}, frames = [];
  const make = (tag, name = tag) => {
    const on = {}, names = new Set(), e = {
      tag, hidden: false, inert: false, textContent: "", dataset: {}, style: {}, parts: [],
      classList: { add: n => names.add(n), remove: n => names.delete(n), contains: n => names.has(n), toggle: (n, to = !names.has(n)) => { to ? names.add(n) : names.delete(n); return to; } },
      addEventListener: (what, f) => { on[what] = f; }, focus() { log.push(`focus ${name}`); }, querySelector: s => make(s, `${name} ${s}`), contains: () => false,
      append(x) { e.parts.push(x); if (x.tag === "iframe") { frames.push(x); log.push(`frame ${x.src}`); } }, remove() { if (tag === "iframe") { e.gone = true; e.contentWindow = null; log.push("frame gone"); } },
      fire: (what, event = {}) => on[what]?.(event),
    };
    return e;
  };
  const get = id => ids[id] ??= make("div", id);
  const document = {
    getElementById: get, querySelector: s => get(s), querySelectorAll: () => [get("sidebar"), get("chat-panel")], activeElement: null,
    createElement: tag => Object.assign(make(tag), { contentWindow: { its: "window" }, contentDocument: page === null ? null : { body: { dataset: page ? { mode: page } : {} } } }),
  };
  const sleeps = [], w = {
    document, location: { origin: "http://127.0.0.1:8080" }, tourStep: -1, endTour: () => { log.push("tour over"); w.tourStep = -1; }, hasLiveDaemon: live, hadLiveDaemon: live, console, clearTimeout, setTimeout: () => 0,
    addEventListener: (what, f) => { (listeners[what] ??= []).push(f); }, fetch: async () => { const status = answer(); if (!status) throw new TypeError("Failed to fetch"); return { status, ok: status === 200 }; },
    switchNav: (el, mode) => log.push(`nav ${mode}`), setDaemonStatus: on => log.push(on ? "connected" : "gone"), openReviewDesk: run => log.push(run === undefined ? "review desk" : `review desk ${run}`), checkDaemonConnection: () => log.push("look for DevSquad"),
  };
  if (office) w.__office3dSleep = asleep => { log.push(asleep ? "sleep" : "wake"); return new Promise(done => sleeps.push(done)); };
  w.window = w; vm.createContext(w);
  vm.runInContext(CODE + "\n;Object.assign(window, { openSwarm, closeSwarm, officeTurn });", w);
  const place = get("swarmPlace");
  return {
    w, log, place, frames, get, asleep: async () => { sleeps.splice(0).forEach(f => f()); await settle(); },
    say: async (data, how = {}) => { for (const f of listeners.message || []) f({ data, source: frames.at(-1)?.contentWindow, origin: w.location.origin, ...how }); await settle(); },
    back: () => { for (const f of listeners["devsquad:back"] || []) f(); },
    full: () => place.classList.contains("full"), line: () => get("swarmLine").textContent,
    retry: () => get("swarmRetry").onclick(),
  };
}
const opened = async how => { const s = studio(how); s.w.openSwarm(); await s.asleep(); s.frames.at(-1)?.fire("load"); s.log.length = 0; return s; };
const steps = s => s.log.filter(x => /sleep|wake|frame/.test(x));

test("the office is asleep before the frame gets its address", async () => {
  const s = studio(); s.w.openSwarm(); await settle();
  assert.deepEqual(steps(s), ["sleep"]); assert.equal(s.place.hidden, false); assert.equal(s.get(".office-canvas-frame").hidden, true); assert.match(s.line(), /Swarm/);
  await s.asleep(); assert.deepEqual(steps(s), ["sleep", "frame /swarm/"]); assert.ok(s.frames[0].title);
});
test("the frame is gone before the office wakes", async () => {
  const s = await opened(); s.w.closeSwarm();
  assert.deepEqual(steps(s), ["frame gone", "wake"]); assert.equal(s.place.hidden, true); assert.equal(s.get(".office-canvas-frame").hidden, false);
});
test("clicks to and fro leave one frame or none", async () => {
  const s = studio(); s.w.openSwarm(); s.w.closeSwarm(); s.w.openSwarm(); s.w.closeSwarm(); await s.asleep();
  assert.equal(s.frames.length, 0); assert.equal(steps(s).at(-1), "wake");
  s.w.openSwarm(); s.w.openSwarm(); s.w.closeSwarm(); s.w.openSwarm(); await s.asleep(); await s.asleep();
  assert.equal(s.frames.length, 1); assert.equal(steps(s).at(-1), "frame /swarm/");
  s.w.closeSwarm(); s.w.closeSwarm(); assert.equal(steps(s).filter(x => x === "frame gone").length, 1);
});
test("an office without 3D is no hindrance", async () => {
  const s = studio({ office: false }); s.w.openSwarm(); await settle(); assert.equal(s.frames.length, 1);
  s.w.closeSwarm(); assert.equal(s.frames[0].gone, true); assert.equal(s.get(".office-canvas-frame").hidden, false);
});
test("an office that hasn't started yet waits until the Swarm is closed", async () => {
  const line = PAGE.match(/^ *(.*await officeTurn\(\);)/m)[1];   // the office's own line
  const start = s => { s.w.started = 0; vm.runInContext(`(async () => { ${line} started++; })()`, s.w); return settle(); };
  const s = studio({ office: false }); await start(s); assert.equal(s.w.started, 1);
  s.w.openSwarm(); await start(s); assert.equal(s.w.started, 0);
  s.w.closeSwarm(); s.w.openSwarm(); await settle(); assert.equal(s.w.started, 0, "closed and opened in one go");
  s.w.closeSwarm(); await settle(); assert.equal(s.w.started, 1);
});
test("the tour's card doesn't stand over the Swarm", async () => {
  const s = studio(); s.w.openSwarm(); assert.ok(!s.log.includes("tour over")); s.w.closeSwarm(); s.w.tourStep = 2; s.w.openSwarm(); assert.ok(s.log.includes("tour over"));
});
test("full screen goes on and off, and nothing behind it can be reached", async () => {
  const s = await opened();
  await s.say({ devsquad: "full" }); assert.equal(s.full(), true); assert.equal(s.get("chat-panel").inert, true);
  await s.say({ devsquad: "full" }); assert.equal(s.full(), false); assert.equal(s.get("chat-panel").inert, false);
  await s.say({ devsquad: "escape" }); assert.equal(s.full(), false);
  await s.say({ devsquad: "full" }); await s.say({ devsquad: "escape" }); assert.equal(s.full(), false);
  await s.say({ devsquad: "full" }); s.w.closeSwarm(); assert.equal(s.full(), false); assert.equal(s.get("sidebar").inert, false);
});
test("review ends the full screen and opens the Review Desk", async () => {
  const s = await opened(); await s.say({ devsquad: "full" }); await s.say({ devsquad: "review" });
  assert.equal(s.full(), false); assert.equal(s.log.filter(x => x === "review desk").length, 1); assert.equal(s.frames[0].gone, undefined);
});
test("the desk opens the run that was on show, and only a run's id counts as one", async () => {
  const s = await opened(); await s.say({ devsquad: "review", run: "task-b4965b34" }); assert.deepEqual(s.log.filter(x => /desk/.test(x)), ["review desk task-b4965b34"]);
  for (const run of [undefined, null, "", 7, true, ["task-1"], { id: "task-1" }, "../task-1", "task 1", "a'b", "task-1\n", "x".repeat(81)]) {
    s.log.length = 0; await s.say({ devsquad: "review", run }); assert.deepEqual(s.log.filter(x => /desk/.test(x)), ["review desk"], String(run));
  }
});
test("nobody else is listened to", async () => {
  const s = await opened();
  for (const data of [{ devsquad: "full" }, { devsquad: "review" }]) {
    await s.say(data, { source: { another: "window" } }); await s.say(data, { source: null }); await s.say(data, { origin: "https://example.com" }); await s.say(data, { origin: "null" });
  }
  for (const data of [null, undefined, "full", 7, {}, { devsquad: "open" }, { devsquad: null }, ["full"], { devsquad: { full: 1 } }]) await s.say(data);
  assert.equal(s.full(), false); assert.deepEqual(s.log, []);
  const frame = s.frames[0], from = frame.contentWindow; s.w.closeSwarm(); s.log.length = 0;
  await s.say({ devsquad: "review" }, { source: from }); await s.say({ devsquad: "review" }, { source: null }); assert.deepEqual(s.log, []);
});
test("a stopped DevSquad is told in words, and a second try can succeed", async () => {
  let up = false; const s = studio({ answer: () => up ? 200 : 0 }); s.w.openSwarm(); await s.asleep();
  assert.equal(s.frames.length, 0); assert.match(s.line(), /DevSquad isn't answering/); assert.equal(s.get("swarmRetry").hidden, false);
  s.retry(); await s.asleep(); assert.equal(s.frames.length, 0); assert.match(s.line(), /isn't answering/);
  s.log.length = 0; s.w.openSwarm(); assert.deepEqual(steps(s), ["sleep"]); await s.asleep(); assert.match(s.line(), /isn't answering/);   // the menu entry tries again too
  up = true; s.retry(); await s.asleep(); assert.equal(s.frames.length, 1); s.frames[0].fire("load"); assert.equal(s.get("swarmRetry").hidden, true); assert.equal(s.line(), "");
});
test("when DevSquad is back, the Swarm goes on by itself, and only if it was waiting", async () => {
  let up = false; const s = studio({ answer: () => up ? 200 : 0 }); s.back(); assert.deepEqual(s.log, []);
  s.w.openSwarm(); await s.asleep(); assert.ok(s.log.includes("gone"), "the window learns it here too, so that it looks for DevSquad");
  up = true; s.back(); await s.asleep(); assert.equal(s.frames.length, 1); s.frames[0].fire("load");
  s.back(); await s.asleep(); assert.equal(s.frames.length, 1); s.w.closeSwarm(); s.back(); await s.asleep(); assert.equal(s.frames.length, 1);
});
test("it stopped between the look and the load: the browser's own error page is never shown", async () => {
  const s = studio({ page: null }); s.w.openSwarm(); await s.asleep(); s.frames[0].fire("load");
  assert.equal(s.frames[0].gone, true); assert.match(s.line(), /isn't answering/);
});
test("a demo without the Swarm says so, and offers no second try", async () => {
  const s = studio({ live: false, answer: () => 404 }); s.w.openSwarm(); await s.asleep();
  assert.equal(s.frames.length, 0); assert.match(s.line(), /demo/); assert.equal(s.get("swarmRetry").hidden, true);
  const t = studio({ live: false, page: "" }); t.w.openSwarm(); await t.asleep(); t.frames[0].fire("load");   // a site that answers every address with its own page
  assert.equal(t.frames[0].gone, true); assert.match(t.line(), /demo/);
});
test("the browser can read every script of the Studio", async () => {
  const scripts = [...PAGE.matchAll(/<script(?: type="(\w+)")?>([^]*?)<\/script>/g)]; assert.ok(scripts.length > 4);
  for (const [, type, code] of scripts) {
    if (type === "importmap") continue; if (type !== "module") { new vm.Script(code); continue; }
    const error = await import("data:text/javascript;base64," + Buffer.from(code).toString("base64")).then(() => null, e => e);
    assert.ok(!(error instanceof SyntaxError), String(error));   // it can't find three.js here, and that's all that may be wrong
  }
});
