/* Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
   Licensed under the MIT License. See LICENSE in the project root. */
import test from "node:test";
import assert from "node:assert/strict";
import { load } from "./load.mjs";

process.env.TZ = "Asia/Dubai";   // the times on the page are the reader's own
const { line, ending, duration, spent, said, clockTime, when, dated, outcome, tell, TEXT } = await load("words");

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
