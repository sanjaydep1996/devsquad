/* Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
   Licensed under the MIT License. See LICENSE in the project root. */
import test from "node:test";
import assert from "node:assert/strict";
import { load } from "./load.mjs";

const { makeAsk } = await load("ask");

/* A browser: time passes in it second by second, or it stands still. Then nothing in it runs, and what was due comes once it goes on */
function browser() {
  const w = { now: 0, asked: [], timers: new Set() };
  const every = (tell, ms) => { const t = { tell, ms, due: w.now + ms }; w.timers.add(t); return () => w.timers.delete(t); };
  const settle = async () => { for (let i = 0; i < 5; i++) await new Promise(setImmediate); };
  const ring = async () => { for (const t of [...w.timers]) if (t.due <= w.now) { t.due = w.now + t.ms; t.tell(); } await settle(); };
  w.ask = makeAsk((path, signal) => new Promise((answer, fail) => {
    w.asked.push({ path, answer, fail }); signal.addEventListener("abort", () => fail(new Error("too late")));
  }), { now: () => w.now, every });
  w.question = path => { const q = { got: "waiting" }; w.ask(path).then(a => { q.got = a; }, e => { q.got = `none: ${e.message}`; }); return q; };
  w.pass = async (seconds, step = 250) => { for (const end = w.now + seconds * 1000; w.now < end;) { w.now += step; await ring(); } };
  w.freeze = async seconds => { w.now += seconds * 1000; await ring(); };
  w.settle = settle;
  return w;
}

test("an answer is given as it is, also when there's no such run", async () => {
  const w = browser();
  for (const answer of [{ runs: [] }, null]) { const q = w.question("runs"); w.asked.at(-1).answer(answer); await w.settle(); assert.deepEqual(q.got, answer); }
  assert.equal(w.timers.size, 0, "nothing keeps running");
});
test("after ten seconds without an answer it's over, and nobody asks twice", async () => {
  const w = browser(), q = w.question("runs"); await w.pass(9.75); assert.equal(q.got, "waiting"); await w.pass(.25); assert.equal(q.got, "none: too late");
  assert.equal(w.asked.length, 1); assert.equal(w.timers.size, 0);
});
test("a browser that stood still for a minute gets its answer all the same", async () => {
  for (const before of [0, 3, 9]) {
    const w = browser(), q = w.question("runs/a"); await w.pass(before);
    await w.freeze(60); assert.equal(q.got, "waiting", "the limit ran out while nobody was awake");
    w.asked.at(-1).answer({ id: "a" }); await w.settle(); assert.deepEqual(q.got, { id: "a" }); assert.equal(w.asked.length, before < 9 ? 1 : 2);   // in its last second it's asked again
  }
});
test("a question that a sleep cut off is asked again, once", async () => {
  const w = browser(), q = w.question("runs"); await w.pass(1); w.now += 3600000;   // the computer slept, and the browser gave up its connections
  w.asked[0].fail(new Error("suspended")); await w.settle(); assert.deepEqual([q.got, w.asked.map(a => a.path)], ["waiting", ["runs", "runs"]]);
  w.asked[1].answer({ runs: [1] }); await w.settle(); assert.deepEqual(q.got, { runs: [1] });
});
test("DevSquad was stopped during the sleep: the page says so after the second question, and soon", async () => {
  const w = browser(), q = w.question("runs"); w.now += 3600000; w.asked[0].fail(new Error("reset")); await w.settle();
  w.asked[1].fail(new Error("refused")); await w.settle(); assert.equal(q.got, "none: refused"); assert.equal(w.asked.length, 2); assert.equal(w.timers.size, 0);
});
test("an answer that isn't one is no reason to ask again", async () => {
  const w = browser(), q = w.question("runs"); w.asked[0].fail(new Error("500")); await w.settle(); assert.equal(q.got, "none: 500"); assert.equal(w.asked.length, 1);
});
test("a page that's slow all the time still finds out that nobody answers", async () => {   // a picture takes two seconds without a graphics card
  const w = browser(), q = w.question("runs"); await w.pass(60, 2000); assert.equal(q.got, "none: too late"); assert.equal(w.asked.length, 1);
});
