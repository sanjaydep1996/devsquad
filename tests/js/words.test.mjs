/* Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
   Licensed under the MIT License. See LICENSE in the project root. */
import test from "node:test";
import assert from "node:assert/strict";
import { load } from "./load.mjs";

const { line, ending, duration, spent } = await load("words");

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
