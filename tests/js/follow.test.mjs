/* Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
   Licensed under the MIT License. See LICENSE in the project root. */
import test from "node:test";
import assert from "node:assert/strict";
import { load } from "./load.mjs";

const { makeFollower } = await load("follow");

/* A made-up DevSquad and the page's clock, which ticks four times a second */
function world() {
  const known = new Map(), w = { asked: [], down: false, now: 0, view: null,
    slept: 0 };   // what the page's own clock didn't count: on some computers it stands still in a sleep
  let age = 0;
  const time = () => (w.now + w.slept) / 1000;   // DevSquad's clock. A running run's last news is now, any other's is what it last recorded
  const entry = ({ id, goal, state, at, news }) => ({ id, goal, state, at, seconds: (state === "running" ? time() + 0.001 : news) - at });
  w.ask = async path => {
    w.asked.push([w.now, path]);
    if (w.down) throw new Error("nobody answers");
    if (path === "runs") return { runs: [...known.values()].sort((a, b) => b.at - a.at).map(entry), now: time() };
    const run = known.get(path.slice("runs/".length));
    return run ? structuredClone({ ...run, ...entry(run), reason: "", steps: [] }) : null;
  };
  w.follower = makeFollower(path => w.ask(path), () => w.now);
  w.run = (id, state, stages = "") => {
    const was = known.get(id), at = was?.at ?? time() + ++age * 1e-6;
    known.set(id, { id, goal: `Goal ${id}`, state, at, news: state === "silent" && was ? was.news : Math.max(at, time()),   // going silent is no news
      stages: stages.split(" ").filter(Boolean).map((stage, i) => ({ stage, at: i, try: 0 })) });
  };
  w.forget = id => known.delete(id);
  w.pass = async (ms, step = 250) => { for (const end = w.now + ms; w.now < end;) { w.now += step; w.view = await w.follower.tick(); } return w.view; };
  w.tick = async () => (w.view = await w.follower.tick());
  /* From now on the answers to these questions wait until answer() lets them through. A list shows DevSquad as it was when asked. */
  const held = [];
  w.hold = which => { const at = w.ask; w.free = () => { w.ask = at; }; w.ask = path => { if (!which(path)) return at(path); const got = at(path); return new Promise(done => held.push(() => done(got))); }; };
  w.answer = async () => { held.splice(0).forEach(go => go()); await new Promise(setImmediate); };
  /* One tick of the page that doesn't wait for the one before it */
  w.glance = async (ms = 250) => { w.now += ms; const v = w.follower.tick(); await new Promise(setImmediate); return Promise.race([v, null]); };
  /* What was on show in this time, each change once: "kind id stage" */
  w.watch = async ms => {
    const seen = [];
    for (const end = w.now + ms; w.now < end;) { const s = show(await w.pass(250)); if (seen.at(-1) !== s) seen.push(s); }
    return seen;
  };
  w.stories = () => w.asked.filter(([, path]) => path !== "runs");
  return w;
}
const show = v => [v.kind, v.story?.id, v.story && (v.shown === v.story.stages.length ? "end" : v.story.stages[v.shown]?.stage ?? "-")].filter(Boolean).join(" ");
const ids = list => list.map(r => r.id);

test("no runs: the example. Runs, but none going on when the page opens: idle", async () => {
  assert.deepEqual(await world().tick(), { kind: "example", story: null, shown: -1, others: [], runs: [] });
  const w = world(); w.run("a", "proven", "plan");   // over a moment before the page opens: nothing new
  const v = await w.pass(20000);
  assert.deepEqual([v.kind, v.story, v.shown, v.others, ids(v.runs)], ["idle", null, -1, [], ["a"]]);
  assert.deepEqual(w.stories(), []);   // while nothing is followed, only the list is asked for
});

test("a view opened in the middle shows the current step at once", async () => {
  const w = world(); w.run("a", "running", "plan test code check");
  const v = await w.tick();
  assert.equal(show(v), "live a check");
  assert.equal(v.story.goal, "Goal a");
});

test("the followed run is asked for once a second and the list every three seconds", async () => {
  const w = world(); w.run("a", "running", "plan");
  await w.tick(); await w.pass(5750);
  assert.deepEqual(w.asked.filter(([, p]) => p === "runs").map(([t]) => t), [0, 3000]);
  assert.deepEqual(w.stories().map(([t]) => t), [0, 1000, 2000, 3000, 4000, 5000]);
});

test("a quick run began before the last look at the list: its repair is still shown", async () => {
  const w = world(); await w.tick(); await w.pass(500);
  w.run("a", "running", "plan test code check fix check review");   // the next look is two and a half seconds away
  assert.deepEqual(await w.watch(7000), ["example", "live a fix", "live a check"]);
  w.run("a", "proven", "plan test code check fix check review pack"); assert.deepEqual(await w.watch(14000), ["live a check", "live a review", "live a pack", "ended a end"]);
  /* the next one begins while the ending stands */
  w.run("b", "running", "plan test code check fix check review"); assert.deepEqual((await w.watch(5000)).slice(0, 2), ["ended a end", "live b fix"]);
});
test("one that was going on when the page opened shows its current step, also with a repair behind it", async () => {
  const w = world(); w.run("a", "running", "plan test code check fix check"); assert.equal(show(await w.tick()), "live a check");
  w.run("b", "running", "plan test code check fix check review"); await w.pass(3000); w.follower.follow("b"); await w.pass(500);
  assert.equal(show(w.view), "live b review", "the person opens it in the middle");
});

/* A run that was over before the page's next look at the list. A person's first ones are often like that: every task fails at once, or there's no model */
const FULL = "plan test code check review pack", REPAIR = "plan test code check fix check review pack";
test("the first run ever is over at once: it's played, and once only", async () => {
  for (const [state, stages, want] of [["proven", FULL, ["live a pack", "ended a end"]], ["unproven", REPAIR, ["live a fix", "live a pack", "ended a end"]],
    ["unproven", "plan test", ["live a plan", "live a test", "ended a end"]], ["stopped", "plan", ["live a plan", "ended a end"]], ["stopped", "", ["ended a end"]]]) {
    const w = world(); await w.tick(); await w.pass(500); w.run("a", state, stages);
    assert.deepEqual(await w.watch(60000), ["example", ...want], `${state}: ${stages}`);
  }
});
test("so is the next one, whatever is on show of the one before", async () => {
  for (const ms of [500, 5000, 9000, 14000, 40000]) {   // its first step, its last one, its ending, and long after that
    const w = world(); await w.tick(); w.run("a", "stopped", "plan test"); await w.pass(3000); await w.pass(ms); w.run("b", "unproven", "plan test"); const seen = await w.watch(60000);
    assert.deepEqual(seen.slice(-3), ["live b plan", "live b test", "ended b end"], `${ms} ms: ${seen}`); assert.equal(seen.filter(s => s.startsWith("ended a")).length, 1);
  }
});
test("of several that are over, only the newest is played", async () => {
  const w = world(); await w.tick(); w.run("a", "stopped", "plan test"); await w.pass(3000); for (const id of ["b", "c", "d"]) { w.run(id, "stopped", "plan"); await w.pass(1000); }
  assert.deepEqual((await w.watch(60000)).filter(s => !s.includes(" a ")), ["live d plan", "ended d end"]);
  const v = world(); await v.tick(); for (const id of ["a", "b"]) v.run(id, "stopped", "plan"); assert.deepEqual(await v.watch(60000), ["example", "live b plan", "ended b end"]);
});
test("one that began and ended while another was going on only lights its room, also when that one is over", async () => {
  let w = world(); w.run("a", "running", "plan"); await w.tick(); await w.pass(4000); w.run("b", "stopped", "plan"); await w.pass(1000); w.run("a", "proven", "plan test");
  assert.equal(show(await w.pass(60000)), "ended a end");   // seen by one list that knows both as over
  w = world(); w.run("old", "proven", "plan"); w.run("a", "running", "plan"); await w.tick(); w.follower.replay("old"); await w.pass(10000);   // the person left it
  w.run("b", "stopped", "plan"); await w.pass(4000); w.run("a", "proven", "plan test"); assert.equal(show(await w.pass(60000)), "replay old end");
  w = world(); await w.tick(); w.run("b", "stopped", "plan"); await w.pass(100); w.run("c", "running", "plan"); assert.deepEqual(await w.watch(6000), ["example", "live c plan"]);   // and what goes on comes first
  w.run("c", "proven", "plan"); assert.equal(show(await w.pass(60000)), "ended c end");
});
test("one that was going on when it was first seen, and is over before the show gets to it, is played too", async () => {
  const w = world(); await w.tick(); w.run("a", "stopped", "plan test"); await w.pass(3000); w.run("b", "running", "plan"); await w.pass(3000); w.run("b", "proven", FULL);
  assert.deepEqual((await w.watch(60000)).filter(s => !s.includes(" a ")), ["live b pack", "ended b end"]);
});
test("a replay isn't pulled away by a run that's over already. After its ending, or when the person stops it, the run is played", async () => {
  const start = async () => { const w = world(); w.run("old", "proven", "plan test"); await w.tick(); w.follower.replay("old"); await w.pass(1000); w.run("b", "stopped", "plan"); return w; };
  let w = await start(); assert.deepEqual(await w.watch(60000), ["replay old plan", "replay old test", "replay old end", "live b plan", "ended b end"]);
  w = await start(); await w.pass(4000); w.follower.stop(); assert.deepEqual(await w.watch(60000), ["live b plan", "ended b end"]);
  w = await start(); await w.pass(4000); w.follower.replay("old"); assert.equal(show(await w.pass(60000)), "replay old end", "the person knew of it and chose another one");
  w = await start(); await w.pass(4000); w.follower.replay("b"); await w.pass(20000); w.follower.stop(); assert.equal(show(await w.pass(20000)), "idle", "seen already");
});
test("a page that stands still for seconds at a time still knows a run that's over: DevSquad says when it began", async () => {
  for (const [age, want] of [[4700, "live a plan"], [12000, "idle"]]) {
    const w = world(); await w.tick(); w.hold(path => path === "runs"); await w.glance(3000); w.now += 6000; w.free(); await w.answer();
    w.run("a", "stopped", "plan"); w.now += age; assert.equal(show(await w.tick()), want, `${age} ms old, and the last list was asked for ${6000 + age} ms ago`);
  }
});
test("a run that began and ended while the computer slept isn't new, also when the page's clock stood still", async () => {
  for (const stood of [true, false]) { const w = world(); await w.tick(); await w.pass(2000); w.run("a", "stopped", "plan"); if (stood) w.slept = 3600000; else w.now += 3600000; assert.equal(show(await w.pass(5000)), "idle"); }
});

/* A run that nobody was told about for a while: the page slept, DevSquad was away, or its answer took long. What's over by now isn't shown as if it happened now */
const AWAY = {
  "a sleep": async (w, ms) => { w.now += ms; },
  "an outage": async (w, ms) => { w.down = true; await w.pass(ms); w.down = false; await w.pass(3000); },
  "a slow answer": async (w, ms) => { w.hold(path => path === "runs"); await w.glance(3000); w.now += ms; w.free(); await w.answer(); await w.pass(3250); },
};
for (const [what, passes] of Object.entries(AWAY)) test(`after ${what}, a run that began meanwhile shows its current step at once`, async () => {
  for (const [stages, step] of [["plan test", "test"], ["plan test code check fix check fix check review", "review"]]) {
    const w = world(); await w.tick(); await w.pass(3000);
    w.now += 100; w.run("a", "running", stages);   // just after the last look at the list
    await passes(w, 60000); const v = await w.pass(500);
    assert.equal(show(v), `live a ${step}`);
  }
});
test("a list that was asked for before a run began, and took a minute, doesn't make that run a new one", async () => {
  for (const [ms, step] of [[60000, "test"], [6000, "plan"]]) {   // six seconds: it did begin just now
    const w = world(); await w.tick(); w.hold(path => path === "runs"); await w.glance(3000);   // asked, and the answer hangs
    w.run("a", "running", "plan test"); w.now += ms; w.free(); await w.answer(); assert.equal(show(await w.tick()), `live a ${step}`, `${ms} ms`);
  }
});
test("a page that stands still for seconds at a time still knows a new run: DevSquad says how old it is", async () => {
  for (const [age, step] of [[4700, "fix"], [11000, "review"]]) {   // without a graphics card, and somebody types in the chat
    const w = world(); await w.tick(); w.hold(path => path === "runs"); await w.glance(3000); w.now += 5500; w.free(); await w.answer();
    w.run("a", "running", "plan test code check fix check review"); w.now += age; assert.equal(show(await w.tick()), `live a ${step}`, `${age} ms old, and the last list was asked for ${5500 + age} ms ago`);
  }
});
test("a look at the list that's ten seconds old is still good enough, an older one isn't", async () => {
  for (const [ms, step] of [[10000, "plan"], [10001, "test"]]) {
    const w = world(); await w.tick(); w.run("a", "running", "plan test"); w.now += ms; assert.equal(show(await w.tick()), `live a ${step}`, `${ms} ms`);
  }
});
test("whether a run began just now is settled when it's first seen, and holds while it waits behind an ending", async () => {
  const w = world(); w.run("a", "running", "plan"); await w.tick(); await w.pass(4000); w.run("a", "proven", "plan test code"); await w.pass(1000);
  w.run("b", "running", "plan test code check fix check review");   // the show of a isn't over yet, and it takes longer than ten seconds
  const seen = await w.watch(20000); assert.deepEqual(seen.slice(seen.indexOf("ended a end"), seen.indexOf("ended a end") + 3), ["ended a end", "live b fix", "live b check"]);
});
test("the page's clock stood still while the computer slept: DevSquad knows that the run isn't new", async () => {
  for (const [slept, step] of [[3600000, "review"], [4000, "fix"]]) {   // four seconds: that one did begin just now
    const w = world(); await w.tick(); await w.pass(2000); w.run("a", "running", "plan test code check fix check review"); w.slept = slept;
    assert.equal(show(await w.pass(1000)), `live a ${step}`, `${slept / 1000} s`);
  }
});
test("a run that came back into the list didn't begin just now", async () => {
  const w = world(); w.run("old", "silent", "plan test code check fix check review"); await w.tick(); w.forget("old"); await w.pass(3000);
  w.run("old", "running", "plan test code check fix check review"); assert.equal(show(await w.pass(3000)), "live old review");
});

test("two runs going on when the page opens: the newest is followed, the other is offered", async () => {
  const w = world(); w.run("a", "running", "plan"); w.run("b", "running", "plan test");
  const v = await w.tick();
  assert.equal(show(v), "live b test");
  assert.deepEqual(ids(v.others), ["a"]);
});

test("a new run is followed by itself, and a second one is offered, not shown", async () => {
  const w = world(); w.run("old", "proven", "plan");
  assert.equal((await w.tick()).kind, "idle");
  w.run("a", "running", "plan");
  assert.equal(show(await w.pass(3000)), "live a plan");
  w.run("b", "running", "plan");
  const v = await w.pass(3000);
  assert.equal(show(v), "live a plan");
  assert.deepEqual(ids(v.others), ["b"]);
  w.run("a", "proven", "plan");
  assert.equal(show(await w.pass(20000)), "ended a end");   // it stays offered after the first one's ending
  assert.deepEqual(ids(w.view.others), ["b"]);
});

test("an offered run is shown by follow, and then the one left behind is offered", async () => {
  const w = world(); w.run("a", "running", "plan"); w.run("b", "running", "plan test");
  await w.tick();
  w.follower.follow("a");
  const v = await w.pass(250);
  assert.equal(show(v), "live a plan");
  assert.deepEqual(ids(v.others), ["b"]);
  w.run("a", "proven", "plan");
  assert.equal(show(await w.pass(20000)), "ended a end");
});

test("a headline's four seconds begin when it comes up, not when its news was asked for", async () => {
  const w = world(); w.run("a", "running", "plan"); await w.tick(); await w.pass(5000);
  w.hold(path => path === "runs/a"); w.run("a", "running", "plan test code");
  w.now += 1000; const slow = w.follower.tick(); await new Promise(setImmediate);   // the page is busy drawing, so nothing else happens until the answer is there
  w.now += 700; await w.answer(); w.free(); assert.equal(show(await slow), "live a test");
  assert.equal(show(await w.pass(3750)), "live a test"); assert.equal(show(await w.pass(250)), "live a code");
});

test("the ending comes only after the last stage was shown for four seconds", async () => {
  const w = world(); w.run("a", "running", "plan");
  await w.tick(); await w.pass(8000);
  w.run("a", "proven", "plan code");
  await w.pass(1000);
  assert.equal(show(w.view), "live a code");   // the record has ended, the show is still behind
  const from = w.now;
  await w.pass(3750);
  assert.equal(show(w.view), "live a code");
  assert.equal(show(await w.pass(250)), "ended a end");
  assert.equal(w.now - from, 4000);
  assert.equal(w.view.shown, 2);
});

test("a run that has ended isn't asked for again", async () => {
  const w = world(); w.run("a", "running", "plan");
  await w.tick();
  w.run("a", "stopped", "plan");
  await w.pass(1000);
  const n = w.stories().length;
  await w.pass(20000);
  assert.equal(w.stories().length, n);
  assert.equal(show(w.view), "ended a end");
});

test("a new run after an ending is followed, once the ending was up for four seconds", async () => {
  const w = world(); w.run("a", "running", "plan");
  await w.tick(); await w.pass(5000);
  w.run("a", "proven", "plan");
  await w.pass(1000);
  assert.equal(show(w.view), "ended a end");
  const ended = w.now;
  w.run("b", "running", "plan");
  await w.pass(3750);
  assert.equal(show(w.view), "ended a end");
  assert.deepEqual(ids(w.view.others), ["b"]);
  assert.equal(show(await w.pass(250)), "live b plan");   // no empty picture in between
  assert.equal(w.now - ended, 4000);
});

test("a live run stays live while it's silent, and what began while it was going on stays offered", async () => {
  const w = world(); w.run("a", "running", "plan test");
  await w.tick();
  w.run("b", "running", "plan");
  await w.pass(3000);
  w.run("a", "silent", "plan test");
  assert.equal(show(await w.pass(20000)), "live a test");
  assert.deepEqual(ids(w.view.others), ["b"]);
});

test("a run that's silent when the page opens isn't going on. When it runs again, it's followed", async () => {
  const w = world(); w.run("a", "silent", "plan test");
  assert.equal(show(await w.tick()), "idle");
  w.run("a", "running", "plan test code");
  assert.equal(show(await w.pass(3000)), "live a code");
});

test("a run without stages waits for them, and goes straight to its ending", async () => {
  const w = world(); w.run("a", "running");
  assert.equal(show(await w.tick()), "live a -");
  assert.equal(w.view.shown, -1);
  w.run("a", "stopped");
  assert.equal(show(await w.pass(1000)), "ended a end");
  assert.equal(w.view.shown, 0);
  w.follower.replay("a");
  await w.pass(250);
  assert.deepEqual([w.view.kind, w.view.shown], ["replay", 0]);
});

test("a replay shows every stage for four seconds, leaves nothing out, then the ending", async () => {
  const w = world(); w.run("a", "proven", "plan test code check review pack");
  await w.tick();
  w.follower.replay("a");
  assert.deepEqual(await w.watch(30000), ["replay a plan", "replay a test", "replay a code", "replay a check", "replay a review", "replay a pack", "replay a end"]);
  assert.equal(w.stories().length, 1);
  w.follower.replay("a");   // once more from the start, without asking again
  assert.equal(show(await w.pass(250)), "replay a plan");
  await w.pass(3750);
  assert.equal(show(w.view), "replay a plan");
  assert.equal(show(await w.pass(250)), "replay a test");
  assert.equal(w.stories().length, 1);
});

test("follow of a run that has ended replays it, replay of one that hasn't follows it", async () => {
  const w = world(); w.run("a", "unproven", "plan test"); w.run("b", "running", "plan test code");
  await w.tick();
  w.follower.follow("a");
  assert.equal(show(await w.pass(250)), "replay a plan");
  w.follower.replay("b");
  assert.equal(show(await w.pass(250)), "live b code");
  w.follower.replay("b");   // already on show: it stays as it is
  assert.equal(show(await w.tick()), "live b code");
});

test("a new run during a replay is followed at once", async () => {
  const w = world(); w.run("a", "proven", "plan test code");
  await w.tick();
  w.follower.replay("a");
  await w.pass(1000);
  w.run("b", "running", "plan");
  assert.equal(show(await w.pass(3000)), "live b plan");
});

test("a run that the person turned away from is offered, not followed", async () => {
  const w = world(); w.run("old", "proven", "plan test"); w.run("a", "running", "plan");
  await w.tick();
  w.follower.replay("old");
  const v = await w.pass(20000);
  assert.equal(show(v), "replay old end");
  assert.deepEqual(ids(v.others), ["a"]);
});

test("the choice holds when it's made before the first answer", async () => {
  const w = world(); w.run("old", "proven", "plan test"); w.run("a", "running", "plan");
  w.follower.replay("old");
  const v = await w.pass(20000);
  assert.equal(show(v), "replay old end");
  assert.deepEqual(ids(v.others), ["a"]);
});

test("an unknown id: back to idle", async () => {
  const w = world(); w.run("a", "proven", "plan");
  await w.tick();
  w.follower.replay("a"); await w.pass(250);
  for (const id of ["nobody", "../x", "", undefined, null, 7]) {
    w.follower.follow(id);
    assert.equal(show(await w.pass(1000)), "idle", String(id));
  }
  assert.ok(w.stories().every(([, p]) => /^runs\/[\w-]+$/.test(p)));
});

test("a run that disappears: back to idle, or to the example", async () => {
  const w = world(); w.run("old", "proven", "plan"); w.run("a", "running", "plan");
  await w.tick();
  w.forget("a");
  const v = await w.pass(1000);
  assert.deepEqual([v.kind, v.story, v.shown, ids(v.runs)], ["idle", null, -1, ["old"]]);
  w.forget("old");
  assert.equal(show(await w.pass(3000)), "example");
});

test("offline in the middle: the picture stays, and it goes on where it was", async () => {
  const w = world(); w.run("a", "running", "plan"); w.run("b", "running", "plan test");
  await w.tick();
  w.down = true;
  const before = await w.pass(750), v = await w.pass(250);
  assert.equal(v.kind, "offline");
  assert.deepEqual([v.story, v.shown, v.runs, v.others], [before.story, before.shown, before.runs, before.others]);
  const n = w.asked.length;
  await w.pass(2750);
  assert.equal(w.asked.length, n);   // it asks again after three seconds, not before
  await w.pass(250);
  assert.ok(w.asked.length > n);
  w.run("b", "proven", "plan test code check");
  await w.pass(10000);
  assert.deepEqual([w.view.kind, w.view.shown], ["offline", 1]);
  w.down = false;
  assert.deepEqual(await w.watch(15000), ["offline b test", "live b code", "live b check", "ended b end"]);
});

test("DevSquad was killed in the middle of a run and is back: nothing is said about the run until its own news is there", async () => {
  const w = world(); w.run("a", "running", "plan test"); await w.tick(); await w.pass(5000);
  w.down = true; assert.equal(show(await w.pass(4000)), "offline a test");
  w.run("a", "stopped", "plan test"); w.down = false; w.hold(path => path === "runs/a");   // the list comes at once, the run's story takes a while
  const seen = new Set(); for (let i = 0; i < 20; i++) { const v = await w.glance(); if (v) seen.add(show(v)); }
  assert.deepEqual([...seen], ["offline a test"]);
  w.free(); await w.answer(); assert.equal(show(await w.glance()), "ended a end");
});
test("an ending on show needs no news after an outage", async () => {
  const w = world(); w.run("a", "running", "plan"); await w.tick(); w.run("a", "proven", "plan"); await w.pass(6000);
  w.down = true; assert.equal(show(await w.pass(4000)), "offline a end"); w.down = false; assert.equal(show(await w.pass(3000)), "ended a end");
});
test("offline from the start: no story, and it goes on by itself", async () => {
  const w = world(); w.run("a", "running", "plan");
  w.down = true;
  assert.deepEqual(await w.tick(), { kind: "offline", story: null, shown: -1, others: [], runs: [] });
  await w.pass(7000);
  w.down = false;
  assert.equal(show(await w.pass(3000)), "live a plan");
});

test("the tab sleeps for ten minutes in a run with a repair: it shows the repair and catches up", async () => {
  const w = world(); w.run("a", "running", "plan test code");
  await w.tick();
  w.run("a", "proven", "plan test code check fix check review pack");
  w.now += 600000;
  assert.equal(show(await w.tick()), "live a fix");
  assert.deepEqual(await w.watch(20000), ["live a fix", "live a pack", "ended a end"]);
});

test("never two questions of the same kind at once", async () => {
  const w = world(); w.run("a", "running", "plan");
  const waiting = [], answer = w.ask;
  w.ask = path => new Promise(done => waiting.push({ path, done: async () => done(await answer(path)) }));
  const ticks = [];
  const more = async ms => { for (const end = w.now + ms; w.now < end; w.now += 250) ticks.push(w.follower.tick()); await new Promise(setImmediate); };
  await more(10000);
  assert.deepEqual(waiting.map(q => q.path), ["runs"]);
  await waiting.shift().done();
  await new Promise(setImmediate);
  await more(10000);
  assert.deepEqual(waiting.map(q => q.path).sort(), ["runs", "runs/a"]);
  while (waiting.length) { await waiting.shift().done(); await new Promise(setImmediate); }
  await Promise.all(ticks);
});

test("a late answer after another run was chosen is thrown away", async () => {
  const w = world(); w.run("old", "proven", "plan test"); w.run("a", "running", "plan");
  await w.tick();
  const answer = w.ask;
  let late;
  w.ask = path => path === "runs/a" ? new Promise(done => { late = async () => done(await answer(path)); }) : answer(path);
  w.now += 1000;
  const slow = w.follower.tick();
  await new Promise(setImmediate);
  w.follower.replay("old");
  w.now += 250;
  assert.equal(show(await w.follower.tick()), "live a plan");   // the old question is still open
  w.run("a", "proven", "plan test code");
  await late();
  assert.equal(show(await slow), "live a plan");
  assert.equal(show(await w.pass(250)), "replay old plan");
});

test("a replay isn't pulled away by a run that was going on when it was chosen, but too new for the last list", async () => {
  const w = world(); w.run("old", "proven", "plan test");
  await w.tick(); await w.pass(250);
  w.run("n", "running", "plan");
  w.follower.replay("old");
  const v = await w.pass(20000);
  assert.equal(show(v), "replay old end");
  assert.deepEqual(ids(v.others), ["n"]);
  w.run("later", "running", "plan");
  assert.equal(show(await w.pass(3000)), "live later plan");   // a run that starts during the replay is still followed
});

test("an older list question that answers after the choice doesn't count as the list after it", async () => {
  const w = world(); w.run("old", "proven", "plan test");
  await w.tick();
  w.hold(path => path === "runs");
  w.now += 2750;
  await w.glance();   // the list is asked for before n starts
  w.run("n", "running", "plan");
  w.follower.replay("old");
  await w.glance();
  await w.answer();   // the old list, without n
  await w.glance();
  await w.answer();   // the one asked after the choice
  w.free();
  const v = await w.pass(20000);
  assert.equal(show(v), "replay old end");
  assert.deepEqual(ids(v.others), ["n"]);
});

test("an older list that already holds the new run doesn't pull the replay away either", async () => {
  const w = world(); w.run("old", "proven", "plan test");
  await w.tick();
  w.run("n", "running", "plan");
  w.hold(path => path === "runs");
  w.now += 2750;
  await w.glance();
  w.follower.replay("old");
  await w.glance();
  await w.answer();
  w.free();
  const v = await w.pass(20000);
  assert.equal(show(v), "replay old end");
  assert.deepEqual(ids(v.others), ["n"]);
});

test("a silent run that was left for a newer one is offered when it speaks again, and never followed by itself", async () => {
  const w = world(); w.run("a", "running", "plan"); await w.tick(); await w.pass(1000);
  w.run("a", "silent", "plan"); await w.pass(4000);
  w.run("b", "running", "plan"); assert.equal(show(await w.pass(3000)), "live b plan");
  w.run("b", "proven", "plan test"); assert.equal(show(await w.pass(12000)), "ended b end");
  w.follower.replay("b"); await w.pass(4000);
  w.run("a", "running", "plan test");
  const seen = await w.watch(12000); assert.deepEqual([seen.filter(s => !s.startsWith("replay b")), ids(w.view.others)], [[], ["a"]]);
  w.follower.follow("a"); assert.equal(show(await w.pass(250)), "live a test", "the person decides");
});
test("it doesn't take over from the ending of the newer one either", async () => {
  const w = world(); w.run("a", "running", "plan"); await w.tick(); w.run("a", "silent", "plan"); await w.pass(4000); w.run("b", "running", "plan"); await w.pass(3000);
  w.run("b", "proven", "plan"); await w.pass(9000); w.run("a", "running", "plan test"); assert.equal(show(await w.pass(9000)), "ended b end"); assert.deepEqual(ids(w.view.others), ["a"]);
  w.run("c", "running", "plan"); assert.equal(show(await w.pass(3000)), "live c plan", "a new one still is");
});

test("a silent run that the person left doesn't take the replay back when it speaks again", async () => {
  const w = world(); w.run("old", "proven", "plan test"); w.run("a", "running", "plan");
  await w.tick();
  w.run("a", "silent", "plan");
  await w.pass(4000);
  w.follower.replay("old");
  await w.pass(4000);
  w.run("a", "running", "plan test");
  const v = await w.pass(10000);
  assert.equal(show(v), "replay old end");
  assert.deepEqual(ids(v.others), ["a"]);
});

test("after a sleep, the run that began after the one on show had ended is followed", async () => {
  const w = world(); w.run("a", "running", "plan");
  await w.tick();
  w.now += 300000; w.run("a", "proven", "plan code");
  w.now += 300000; w.run("b", "running", "plan");
  await w.tick();
  assert.equal(show(w.view), "live a code");
  assert.deepEqual(await w.watch(12000), ["live a code", "ended a end", "live b plan"]);
});

test("after an outage, too", async () => {
  const w = world(); w.run("a", "running", "plan");
  await w.tick();
  w.down = true;
  await w.pass(10000);
  w.run("a", "proven", "plan");
  await w.pass(5000);
  w.run("b", "running", "plan");
  await w.pass(5000);
  w.down = false;
  assert.equal(show(await w.pass(60000)), "live b plan");
});

test("a run that began while the one on show was going on stays offered, also when both are only seen after the end", async () => {
  const w = world(); w.run("a", "running", "plan");
  await w.tick();
  w.now += 60000; w.run("b", "running", "plan");
  w.now += 60000; w.run("a", "proven", "plan");
  const v = await w.pass(20000);
  assert.equal(show(v), "ended a end");
  assert.deepEqual(ids(v.others), ["b"]);
});

test("DevSquad was killed in the middle of a run: the next run is followed at once", async () => {
  const w = world(); w.run("a", "running", "plan test");
  await w.tick();
  w.now += 400000; w.run("a", "silent", "plan test");
  assert.equal(show(await w.pass(4000)), "live a test");
  w.run("b", "running", "plan");
  assert.equal(show(await w.pass(3000)), "live b plan");
});

test("while a chosen run's first answer is on its way, the picture stays", async () => {
  const w = world(); w.run("old", "proven", "plan test"); w.run("a", "running", "plan code");
  await w.tick();
  w.hold(path => path === "runs/old");
  w.follower.replay("old");
  for (let i = 0; i < 4; i++) {
    const v = await w.glance();
    if (v) assert.equal(show(v), "live a code");   // the first of these ticks is still waiting for the answer
  }
  assert.equal(show(await w.glance()), "live a code");
  await w.answer();
  assert.equal(show(await w.glance()), "replay old plan");
});

test("while a newly followed run's first answer is on its way, the picture stays", async () => {
  const w = world(); w.run("a", "running", "plan");
  await w.tick();
  w.run("a", "proven", "plan"); await w.pass(5000);
  w.run("b", "running", "plan");
  w.hold(path => path === "runs/b");
  for (let i = 0; i < 20; i++) { const v = await w.glance(); if (v) assert.equal(show(v), "ended a end"); }   // b gets listed meanwhile
  assert.equal(show(await w.glance()), "ended a end");
  w.free();
  await w.answer();
  assert.equal(show(await w.glance()), "live b plan");
});

test("a choice while offline keeps the picture until there's an answer", async () => {
  const w = world(); w.run("old", "proven", "plan test"); w.run("a", "running", "plan code");
  await w.tick();
  w.down = true;
  await w.pass(3000);
  for (const id of ["old", "a"]) {
    w.follower.follow(id);
    assert.equal(show(await w.pass(1000)), "offline a code");
  }
  w.follower.replay("old");
  w.down = false;
  assert.equal(show(await w.pass(3000)), "replay old plan");
});

test("a replay of the run on show, chosen while offline, keeps the ending", async () => {
  const w = world(); w.run("a", "running", "plan");
  await w.tick();
  w.run("a", "proven", "plan"); await w.pass(6000);
  w.down = true; await w.pass(3000);
  w.follower.replay("a");
  assert.equal(show(await w.pass(1000)), "offline a end");
});

test("entries without times break nothing, and what began meanwhile is on offer", async () => {
  let state = "running", more = [], now = 0;
  const follower = makeFollower(path => path === "runs" ? { runs: [...more, { id: "a", state }] } : { state: path === "runs/a" ? state : "running", stages: [{ stage: "plan" }] }, () => now);
  await follower.tick();
  state = "proven"; more = [{ id: "b", state: "running" }];
  let v;
  for (now = 250; now <= 20000; now += 250) v = await follower.tick();
  assert.equal(show(v), "ended end");
  assert.deepEqual(ids(v.others), ["b"]);
});

test("whatever ask does or answers, nothing throws", async () => {
  const odd = [undefined, null, 0, "text", [], {}, { runs: 7 }, { runs: [null, 3, {}, { id: 5 }] }, { stages: 1 }, { runs: [{ id: "a", state: "running" }] }];
  const asks = [undefined, () => { throw new Error("at once"); }, () => Promise.reject(null), ...odd.map(a => () => a), ...odd.map(a => path => path === "runs" ? { runs: [{ id: "a", state: "running" }] } : a),
    path => path === "runs" ? { runs: [{ id: "a", state: "running" }] } : { state: "running", stages: [null, 3] }];
  for (const ask of asks) {
    let now = 0; const follower = makeFollower(ask, () => now);
    for (; now < 8000; now += 500) { const v = await follower.tick(); assert.ok(Array.isArray(v.runs) && Array.isArray(v.others)); }
    for (const id of ["a", "b", {}]) { follower.follow(id); follower.replay(id); await follower.tick(); }
  }
});

test("the followed run was pushed out of the list by newer ones: the next run is followed, not offered for good", async () => {
  const w = world(); w.run("a", "running", "plan test");
  await w.tick();
  const answer = w.ask;
  w.ask = async path => { const got = await answer(path); return path === "runs" ? { runs: got.runs.filter(r => r.id !== "a") } : got; };
  w.run("a", "proven", "plan test");
  await w.pass(5000);
  assert.equal(show(w.view), "ended a end");
  w.run("b", "running", "plan");
  assert.equal(show(await w.pass(8000)), "live b plan");
});

test("its record was deleted: the run that goes on is followed", async () => {
  const w = world(); w.run("a", "running", "plan test");
  await w.tick(); await w.pass(2500);
  w.down = true; await w.pass(1000);
  w.forget("a"); w.run("b", "running", "plan");
  w.down = false;
  assert.equal(show(await w.pass(6000)), "live b plan");
});

test("stop leaves a replay: back to idle, and a new run is still followed by itself", async () => {
  const w = world(); w.run("old", "proven", "plan test");
  await w.tick();
  w.follower.replay("old");
  assert.equal(show(await w.pass(1000)), "replay old plan");
  w.follower.stop();
  assert.equal(show(await w.tick()), "idle");
  assert.equal(show(await w.pass(20000)), "idle");
  w.run("a", "running", "plan");
  assert.equal(show(await w.pass(3000)), "live a plan");
});

test("stop leaves an ending and a live run too. The live one goes on offer", async () => {
  const w = world(); w.run("a", "running", "plan");
  await w.tick();
  w.follower.stop();
  const v = await w.pass(20000);
  assert.equal(show(v), "idle");
  assert.deepEqual(ids(v.others), ["a"]);
  w.follower.follow("a"); w.run("a", "proven", "plan");
  assert.equal(show(await w.pass(9000)), "replay a end");
  w.follower.stop();
  assert.equal(show(await w.pass(9000)), "idle");
});

test("stop with nothing on show changes nothing", async () => {
  const w = world();
  w.follower.stop();
  assert.equal(show(await w.tick()), "example");
  w.follower.stop(); w.follower.stop();
  assert.equal(show(await w.pass(5000)), "example");
});
