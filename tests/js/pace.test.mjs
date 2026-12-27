/* Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
   Licensed under the MIT License. See LICENSE in the project root. */
import test from "node:test";
import assert from "node:assert/strict";
import { load } from "./load.mjs";

const { HOLD, next } = await load("pace");

test("a shape stays for four seconds", () => { assert.equal(HOLD, 4000); assert.equal(next(["plan", "test"], 0, 0, 3999), 0); assert.equal(next(["plan", "test"], 0, 0, 4000), 1); });
test("a view opened in the middle starts at the current step", () => assert.equal(next(["plan", "test", "code", "check"], -1, 0, 0), 3));
test("a run that began while the page was open starts with its first step", () => { assert.equal(next(["plan"], -1, 0, 0, true), 0); assert.equal(next(["plan", "test"], -1, 0, 0, true), 0); });
test("noticed late, it catches up, but not without a repair", () => {
  assert.equal(next(["plan", "test", "code", "check"], -1, 0, 0, true), 3); assert.equal(next(["plan", "test", "code", "check", "fix", "check", "review"], -1, 0, 0, true), 4);
});
test("a show that is behind catches up", () => assert.equal(next(["plan", "test", "code", "check"], 0, 0, 5000), 3));
test("but it never leaves out a repair", () => assert.equal(next(["plan", "test", "code", "check", "fix", "check", "review"], 1, 0, 5000), 4));
test("with two waiting, the next one comes", () => assert.equal(next(["plan", "test", "code"], 0, 0, 4000), 1));
test("the last stage stays, and without stages nothing is shown", () => { assert.equal(next(["plan", "test"], 1, 0, 99999), 1); assert.equal(next([], -1, 0, 0), -1); assert.equal(next([], -1, 0, 0, true), -1); });
