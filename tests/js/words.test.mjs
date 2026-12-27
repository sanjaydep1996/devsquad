/* Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
   Licensed under the MIT License. See LICENSE in the project root. */
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { load } from "./load.mjs";

process.env.TZ = "Asia/Dubai";   // the times on the page are the reader's own
const { line, ending, duration, spent, said, clockTime, when, dated, outcome, decided, script, handed, tell, TEXT } = await load("words");

test("the headlines are the design's", () => {
  assert.equal(line("plan", 0), "Apex plans your task");
  assert.equal(line("test", 0), "Gamma writes a test that has to fail first");
  assert.equal(line("code", 0), "Alpha writes the code");
  assert.equal(line("check", 1), "Gamma runs all your tests");
  assert.equal(line("fix", 1), "A test failed. Alpha fixes the code, try 1 of 3");
  assert.equal(line("fix", 3), "A test failed. Alpha fixes the code, try 3 of 3");
  assert.equal(line("review", 0), "Apex reads the change with fresh eyes");
  assert.equal(line("pack", 0), "Delta packs it up for you");
  assert.equal(ending("proven"), "Proven. Your change is ready for you");
  assert.equal(ending("unproven"), "Not proven");
  assert.equal(ending("stopped"), "The run stopped before its end");
});
test("from the fourth try on, no highest number is named", () => assert.equal(line("fix", 4), "A test failed. Alpha fixes the code, try 4"));
test("what isn't known has no words", () => { for (const odd of ["nothing", "constructor", undefined]) { assert.equal(line(odd, 1), ""); assert.equal(ending(odd), ""); } });
test("a duration reads like a clock", () => {
  assert.deepEqual([48, 125, 3725, 48.9, 3600].map(duration), ["0:48", "2:05", "1:02:05", "0:48", "1:00:00"]);
  assert.deepEqual([-5, NaN, Infinity, undefined, null, "soon"].map(duration), ["0:00", "0:00", "0:00", "0:00", "0:00", "0:00"]);
});
test("a stage took until the next one began, the last one until the run's end", () => {
  const story = { seconds: 30, stages: [{ stage: "plan", at: 0 }, { stage: "test", at: 7 }, { stage: "code", at: 19 }] };
  assert.deepEqual([0, 1, 2].map(i => spent(story, i)), [7, 12, 11]);
  assert.deepEqual([spent(story, -1), spent(story, 3), spent(null, 0), spent({ stages: [null] }, 0)], [0, 0, 0, 0]);
});

/* 27 December 2026, 14:32 in Dubai */
const AT = Date.parse("2026-12-27T14:32:00+04:00") / 1000, NOW = AT + 5000;
test("times are the reader's own, with 24 hours", () => {
  assert.equal(clockTime(AT), "14:32");
  assert.equal(clockTime(Date.parse("2026-12-27T00:05:09+04:00") / 1000), "00:05");
  assert.equal(when(AT, NOW), "today 14:32");
  assert.equal(when(AT - 86400, NOW), "26 Dec 14:32");
  assert.equal(when(Date.parse("2026-12-26T23:59:00+04:00") / 1000, Date.parse("2026-12-27T00:01:00+04:00") / 1000), "26 Dec 23:59");   // two minutes ago, but not today
  assert.equal(when(AT - 365 * 86400, NOW), "27 Dec 14:32");
  assert.deepEqual([dated(AT, NOW), dated(AT - 86400, NOW)], ["Your run today at 14:32", "Your run on 26 Dec at 14:32"]);
  for (const odd of [undefined, null, NaN, "soon", 1e300]) assert.deepEqual([clockTime(odd), when(odd, NOW), dated(odd, NOW)], ["", "", "Your run"]);
});
test("every state has its word", () => assert.deepEqual(["proven", "unproven", "stopped", "silent", "running", "odd", "constructor"].map(outcome),
  ["Proven", "Not proven", "Stopped", "Silent", "Going on", "", ""]));

const story = more => ({ id: "a", goal: "A task", state: "running", at: AT, seconds: 68, reason: "", stages: [{ stage: "plan", at: 1, try: 0 },
  { stage: "test", at: 20, try: 0 }],
  steps: [{ at: 0, agent: "System", text: "Looking around" }, { at: 1, agent: "Apex", text: "Planning" }, { at: 9, agent: "Apex", text: "The plan is ready" },
    { at: 20, agent: "Gamma", text: "Writing the test" }, { at: 22, agent: "System", text: "Locked in" }, { at: 23, agent: "Gamma", text: "" }], ...more });
test("what the agent said last in a stage", () => {
  assert.deepEqual([-1, 0, 1, 2].map(i => said(story(), i)), ["Looking around", "The plan is ready", "Writing the test", ""]);
  assert.equal(said(story({ stages: [] }), -1), "Locked in");   // no stage yet: the last thing anyone said
  assert.equal(said(story({ stages: [{ stage: "fix", at: 0 }], steps: [{ at: 1, agent: "System", text: "Only the system spoke" }] }), 0), "Only the system spoke");
  const quick = story({ stages: [{ stage: "plan", at: 0 }, { stage: "test", at: 0 }], steps: [{ at: 0, agent: "Apex", text: "Plan" }, { at: 0, agent: "Gamma", text: "Test" }] });
  assert.deepEqual([said(quick, 0), said(quick, 1)], ["Plan", "Test"]);   // both within the same moment
  for (const odd of [null, {}, { stages: null, steps: 3 }, { stages: [null], steps: [null, {}, { text: 5 }] }]) assert.equal(typeof said(odd, 0), "string");
});
const live = (more, view) => ({ kind: "live", story: story(more), shown: 1, others: [], runs: [], ...view });
test("a live stage: its headline, what was said, and the time so far", () => {
  assert.deepEqual(tell(live()), { line: "Gamma writes a test that has to fail first", note: "Writing the test", time: "0:48 so far" });
  assert.equal(tell(live(), 2.9).time, "0:50 so far");   // seconds since the last answer count too
  assert.deepEqual(tell(live({}, { shown: 0 }), 9), { line: "Apex plans your task", note: "The plan is ready",
    time: "0:19" });   // over already: no "so far", and it doesn't grow
  assert.equal(tell(live({ state: "proven" }), 9).time, "0:48");   // the record has ended, the show is still behind
  assert.equal(tell(live({}, { kind: "replay" }), 9).time, "0:48");
  assert.equal(tell(live({ seconds: 20.4, state: "proven" })).time, "");   // it took no time worth telling
  assert.deepEqual(tell(live({}, { shown: -1 })), { line: "DevSquad is starting", note: "Looking around", time: "" });
});
test("silent: since when there's no news", () => assert.deepEqual(tell(live({ state: "silent" }), 9), { line: "Gamma writes a test that has to fail first",
  note: "No news since 14:33", time: "" }));
test("the endings", () => {
  const end = more => tell(live(more, { kind: "ended", shown: 2 }), 9);
  assert.deepEqual(end({ state: "proven", seconds: 125 }), { line: "Proven. Your change is ready for you", note: "It took 2:05.", time: "" });
  assert.equal(end({ state: "proven", seconds: 125, reason: "Proven: the test failed before the change and the whole suite passes after it." }).note,
    "The test failed before the change and the whole suite passes after it. It took 2:05.");
  assert.deepEqual(end({ state: "unproven", reason: "No tests ran." }), { line: "Not proven", note: "No tests ran.", time: "" });
  assert.deepEqual(end({ state: "stopped", reason: "" }), { line: "The run stopped before its end", note: "", time: "" });
  assert.equal(tell(live({ state: "proven", stages: [] }, { kind: "replay", shown: 0 })).line, "Proven. Your change is ready for you");
});
test("nothing on show, and nobody there", () => {
  const none = kind => tell({ kind, story: null, shown: -1, others: [], runs: [] });
  assert.deepEqual(none("idle"), { line: "Give DevSquad a task, and watch it happen", note: "Each lit room is one of your finished runs.", time: "" });
  assert.deepEqual(none("offline"), { line: "DevSquad isn't answering. This goes on when it's back.", note: "", time: "" });
  assert.deepEqual(tell(live({}, { kind: "offline" })), none("offline"));
  assert.equal(none("example").note, "Give DevSquad a task in the chat, and your own run plays here.");
  assert.deepEqual([TEXT.acts, TEXT.example, TEXT.empty], ["320 robots act out this one run.", "Example, not your runs", "No runs yet. Give DevSquad a task in the chat."]);
});

test("an ending says what was decided about the change", () => {
  assert.deepEqual(["", "applied", "rejected"].map(d => ending("proven", d)), ["Proven. Your change is ready for you", "Proven, and applied", "Proven, and rejected"]);
  assert.deepEqual(["", "applied", "rejected"].map(d => ending("unproven", d)), ["Not proven", "Not proven, but applied", "Not proven, and rejected"]);
  assert.equal(ending("stopped", "applied"), "The run stopped before its end");
  for (const odd of [undefined, null, "soon", "constructor", {}]) assert.equal(ending("proven", odd), "Proven. Your change is ready for you");
});
test("the newest word about the decision counts: the list's, and the story's when the list says nothing", () => {
  const list = decision => decision === undefined ? [] : [{ id: "a", decision }];
  const of = (inStory, inList) => decided({ story: { id: "a", decision: inStory }, runs: [{ id: "b", decision: "rejected" }, ...list(inList)] });
  assert.deepEqual([of("", ""), of("", "applied"), of("applied", "rejected"), of("applied", ""), of("applied"), of(undefined, null), of("odd", "odd")],
    ["", "applied", "rejected", "applied", "applied", "", ""]);
  assert.deepEqual([decided({ story: null, runs: [] }), decided({ story: { id: "a" } })], ["", ""]);
  const end = decision => tell(live({ state: "proven" }, { kind: "ended", shown: 2, runs: [{ id: "a", decision }] }));
  assert.deepEqual([end("").line, end("applied").line, end("rejected").line], ["Proven. Your change is ready for you", "Proven, and applied", "Proven, and rejected"]);
  assert.equal(end("applied").note, end("").note);
});
test("who hands a page to whom is the table's word, and only somebody who has worked has a page", () => {
  /* the table of the public page: STAGES in app.js */
  const app = readFileSync(new URL("../../devsquad/web/swarm/app.js", import.meta.url), "utf8"), table = [...app.matchAll(/\{ id: "(\w+)".*?lit: (-?\d)(?:, pass: (\[\[.*?\]\]))?/g)].map(([, id, lit, pass]) => ({ id, lit: +lit, pass: pass && JSON.parse(pass) }));
  assert.equal(table.length, 8);
  const pages = names => { const story = { stages: names.split(" ").map(stage => ({ stage })) }; return story.stages.map((_, i) => handed(story, i, table).map(([a, b]) => "AGLD"[a] + "AGLD"[b]).join("+")); };
  assert.deepEqual(pages("plan test code check fix check review pack"), ["", "AG", "GL+AL", "LG", "GL", "LG", "LA", ""]);   // Apex, Gamma, aLpha, Delta
  assert.deepEqual(pages("code check review"), ["", "LG", "LA"]); assert.deepEqual(pages("plan review"), ["", ""]);
  for (const [story, i] of [[null, 0], [{}, 0], [{ stages: [null, { stage: "odd" }] }, 1], [{ stages: [{ stage: "plan" }] }, -1], [{ stages: [{ stage: "plan" }] }, 1]]) assert.deepEqual(handed(story, i, table), []);
});
test("the four agents' script: who said what, and which stage began with it", () => {
  const at = (at, agent, text) => ({ at, agent, text }), stage = (stage, at) => ({ stage, at });
  const told = { stages: [stage("plan", 1), stage("test", 5), stage("code", 9), stage("check", 9), stage("fix", 12), stage("check", 14), stage("test", 15)],
    steps: [at(0, "System", "Hello"), at(1, "Apex", "Plan"), at(3, "Gamma", "I listen"), at(5, "Gamma", "Test"), at(6, "Apex", "Reading"),
      at(9, "Alpha", "Code"), at(9, "Gamma", "Check"), at(12, "Alpha", "Fix"), at(13, "System", "Locked"), at(14, "Gamma", "Again"), at(15, "Gamma", "Once more")] };
  assert.deepEqual(script(told).map(b => b.begins), [-1, 0, -1, 1, -1, 2, 3, 4, -1, 5, 6]);
  assert.deepEqual(script({ ...told, steps: told.steps.filter(s => s.text !== "Check") }).map(b => b.begins), [-1, 0, -1, 1, -1, 2, 4, -1, 5, 6]);   // a stage's own step is missing
  assert.deepEqual(script(told)[0], { agent: "System", text: "Hello", begins: -1 });
  assert.deepEqual(script({ steps: [null, {}, { agent: 7, text: null }] }), [{ agent: "", text: "", begins: -1 }, { agent: "7", text: "", begins: -1 }]);
  for (const odd of [null, {}, { steps: 3 }, { stages: [null], steps: [] }]) assert.deepEqual(script(odd), []);
});
test("own.js holds no text of its own: whatever a person reads comes from here", () => {
  const code = readFileSync(new URL("../../devsquad/web/swarm/own.js", import.meta.url), "utf8").replace(/\/\*[\s\S]*?\*\//g, "").replace(/\/\/.*$/gm, "");
  assert.deepEqual([...code.matchAll(/"([^"\n]*)"|`([^`]*)`/g)].map(m => m[1] ?? m[2]).filter(t => /^[A-Z][a-z]/.test(t)), []);
  for (const text of Object.values(TEXT)) assert.ok(typeof text === "string" && text);
});
