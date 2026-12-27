/* Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
   Licensed under the MIT License. See LICENSE in the project root. */
/* The page inside DevSquad: it follows the person's own runs. follow.js decides what's on show, words.js says it, and this file puts it on the
   page and tells the scene in app.js which shape to build. app.js loads it only when DevSquad is behind the page.
   Whatever comes from a run is untrusted. It gets onto the page as text only, never as HTML. */
import { makeFollower } from "./follow.js";
import { HOLD } from "./pace.js";
import { TEXT, dated, decided, duration, outcome, script, tell, when, why } from "./words.js";

const PATIENCE = 10000, PICTURE = 1000 / 30;   // milliseconds: how long an answer may take, and the least time between two pictures while DevSquad works
const LIGHT = { proven: [255, 208, 150], other: [150, 184, 222], none: [27, 32, 39] };   // a room is warm for a proven run, cool for any other that ended, dark for none
const ICON = { play: "M7 4.5v15l12.5-7.5z", stop: "M6.5 6.5h11v11h-11z" };
const over = r => r.state === "proven" || r.state === "unproven" || r.state === "stopped", today = () => Date.now() / 1000;

/* A piece of the page. Its texts are set as text, so nothing in them is ever run or drawn */
function el(tag, more = {}, ...inside) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(more)) k in e ? e[k] = v : e.setAttribute(k, v);
  e.append(...inside); return e;
}
const button = (id, text = "", look = "quiet") => el("button", { type: "button", id, className: look, textContent: text, hidden: true });
/* only what's different is touched: this runs four times a second */
const put = (e, text) => { if (e.textContent !== text) e.textContent = text; }, hide = (e, yes) => { if (e.hidden !== yes) e.hidden = yes; };

/* A question to DevSquad: null when there's no such run, an error when it doesn't answer */
async function ask(path) {
  const stop = new AbortController(), late = setTimeout(() => stop.abort(), PATIENCE);
  try {
    const r = await fetch(`../api/v7/swarm/${path}`, { signal: stop.signal, cache: "no-store" });
    if (r.status === 404) return null;
    if (!r.ok) throw Error(r.status);
    return await r.json();
  } finally { clearTimeout(late); }
}

export function makeOwn(app) {
  const { $, TEAM, STAGES, calm, body } = app, teams = [], framed = window.parent !== window;
  const send = what => { if (framed) window.parent.postMessage({ devsquad: what }, location.origin); };
  /* The list is the first thing that's needed. Whatever isn't a list is no answer */
  const follower = makeFollower(async path => {
    const answer = await ask(path); if (path !== "runs") return answer;
    if (!Array.isArray(answer?.runs)) throw Error("no list"); listed = true; return answer;
  }, () => performance.now());
  const asleep = () => document.hidden || innerWidth < 3 || innerHeight < 3;   // nobody can see the page
  let following = true, listed = false, slept = false, view = { kind: "", story: null, shown: -1, others: [], runs: [] };
  let last = "", heard = 0, told = { of: "", took: 0 };       // the kind before DevSquad went away, when this story came, and the longest time told about a stage
  let scene = "", size = "", lights = null, rooms = [], due = 0;   // what the scene shows, how much room the words take, the lit rooms, and when the next picture may come
  let reading = null, rows = null;                            // what's in the panel of the four agents and in My runs, while they're open

  /* ---------- what only this page has. It's made here, so the public page stays as it is ---------- */
  /* the run on show: its task, when it was if it's a replay, and that it's one run */
  function block() {
    const task = el("span"), day = el("span"), line = el("p", { className: "task" }, el("b", { textContent: TEXT.task }), " ", task);
    const again = el("p", {}, el("b", { textContent: TEXT.replay }), " ", day), root = el("div", { className: "mine" }, line, again, el("p", { textContent: TEXT.acts }));
    return { root, set(short = false) {   // short: the goal and the day are there already
      const s = view.story; hide(root, !s); if (!s) return;
      const goal = String(s.goal ?? ""); put(task, goal); line.title = goal; hide(line, !goal || short);
      put(day, when(s.at, today())); hide(again, last !== "replay" || short);
    } };
  }
  const mine = block(), time = el("p", { id: "time", role: "timer", hidden: true });
  const label = el("p", { id: "example", className: "example", textContent: TEXT.example, hidden: true });
  const desk = framed ? button("desk", TEXT.desk, "go") : el("a", { id: "desk", className: "go", href: "/", textContent: TEXT.open, hidden: true });
  const again = button("again"), stop = button("stop", TEXT.stop), other = button("other", TEXT.other);
  const crew = button("crew", TEXT.crew), openList = button("openRuns", TEXT.mine), full = button("openFull", TEXT.full);
  const list = el("aside", { className: "sheet wide", id: "runs", role: "dialog", "aria-labelledby": "runsName", hidden: true });
  const tip = el("div", { id: "tip", hidden: true }, el("b"), el("span"));
  mine.root.id = "mine"; openList.setAttribute("aria-haspopup", "dialog"); hide(openList, false); hide(full, !framed);
  $("note").after(time); $("say").querySelector("div").after(mine.root, label); $("acts").append(desk, again, stop, other);
  $("view").after(el("div", { id: "glow" })); $("openResults").after(crew, openList, full); $("results").after(list, tip);
  const PICTURED = [$("view").getAttribute("aria-label"), TEXT.picture];

  /* ---------- what a person can do ---------- */
  const newest = () => view.runs.find(over), ending = () => !!view.story && view.shown >= view.story.stages.length;
  const choose = id => { follower.follow(id); beat(); }, leave = () => { follower.stop(); beat(); }, replay = () => { const r = view.story || newest(); if (r) choose(r.id); };
  if (framed) desk.onclick = () => send("review");
  full.onclick = () => send("full"); again.onclick = replay; stop.onclick = leave; other.onclick = () => { if (view.others.length) choose(view.others[0].id); };
  openList.onclick = () => list.hidden ? openRuns() : app.closeResults(); crew.onclick = () => openCrew();
  /* the first thing there is to do, for the keyboard when what it was on goes away */
  const usable = e => e.getClientRects().length > 0 && getComputedStyle(e).visibility !== "hidden";
  const main = () => [desk, again, stop, other, $("play"), openList].find(usable) || openList;

  /* ---------- the words ---------- */
  function words() {
    const { kind, story, shown } = view, held = document.activeElement, end = ending(), here = kind !== "offline";
    /* DevSquad says once a second how long the run has taken. In between the page counts by itself, and it never counts back */
    let since = (performance.now() - heard) / 1000;
    if (story) {
      const of = `${story.id} ${shown}`; if (told.of === of) since = Math.max(since, told.took - story.seconds);
      told = { of, took: story.seconds + since };
    }
    const t = kind ? tell(view, since) : { line: "", note: TEXT.loading, time: "" };
    if (kind === "idle" && body.dataset.mode === "plain") t.note = "";   // without the picture there are no rooms to speak of
    body.dataset.kind = kind || "wait"; body.dataset.stage = app.stage; hide(label, true); mine.set(); hide(crew, !story);
    put($("line"), t.line); put($("note"), t.note); put(time, t.time); hide($("note"), !t.note); hide(time, !t.time);
    $("note").title = t.note; $("note").className = end ? "why" : "";

    for (const id of ["go", "wrong", "openTour", "openAbout", "openResults", "agents"]) hide($(id), true);
    hide(desk, !(here && end && story.state !== "stopped" && !decided(view)));   // nothing waits there after a run that stopped, or when somebody has decided
    hide(stop, kind !== "replay");
    hide(other, !(here && view.others.length)); other.title = view.others[0]?.goal || "";
    put(again, end ? TEXT.again : TEXT.last); again.className = kind === "idle" ? "go" : "quiet"; hide(again, !(here && (end || kind === "idle" && newest())));
    hide($("acts"), [desk, again, stop, other].every(b => b.hidden));

    /* the round button does the same as the one with words */
    const round = kind === "replay" && !end ? TEXT.stop : again.hidden ? "" : again.textContent, play = $("play");
    hide(play, !round); play.disabled = false; play.setAttribute("aria-label", round || TEXT.play); $("playIcon").setAttribute("d", round === TEXT.stop ? ICON.stop : ICON.play);
    $("film").classList.toggle("bare", !round); hide($("film"), false); steps(end);

    if (held !== body && held?.isConnected && !usable(held) && document.hasFocus()) main().focus({ preventScroll: true });
    if (!app.team && $("marks").childElementCount) app.S3?.marks();   // the names of the four, or the floors of the recordings
    const now = `${$("say").offsetWidth} ${$("say").offsetHeight}`; if (now !== size) { size = now; app.S3?.aim(false, true); }
  }
  /* the eight stages say where the run is. Nobody can press them here */
  function steps(end) {
    const s = view.story, box = $("stages"), names = s ? s.stages.map(x => x?.stage) : [], had = new Set(names), past = new Set(names.slice(0, view.shown + 1));
    if (s && over(s) && s.state !== "stopped") { had.add("result"); if (end) past.add("result"); }
    if (!box.querySelector(".step")) box.replaceChildren(...STAGES.map(({ name, lit }) => {
      const who = el("small", { textContent: lit < 0 ? TEXT.all : TEAM[lit][0] }); who.style.setProperty("--c", lit < 0 ? "#fff" : TEAM[lit][2]);
      return el("li", {}, el("div", { className: "step" }, el("i"), el("b", { textContent: name }), who));
    }));
    [...box.children].forEach(({ firstChild: step, classList }, i) => {
      classList.toggle("dim", !!s && !had.has(STAGES[i].id)); i === app.stage ? step.setAttribute("aria-current", "step") : step.removeAttribute("aria-current");
      if (i !== app.stage || !app.S3) step.firstChild.style.setProperty("--p", past.has(STAGES[i].id) ? 1 : 0);   // the scene draws the one that's on
    });
  }
  /* the 80 recordings, as on the public page. Nobody may take them for their own runs */
  function example() {
    const away = view.kind === "offline", plain = body.dataset.mode === "plain";
    body.dataset.kind = "example"; hide(label, false); hide($("note"), away); $("note").className = $("note").title = "";
    for (const e of [mine.root, time, desk, again, stop, other, crew]) hide(e, true);
    for (const e of [$("acts"), $("play"), $("openTour"), $("openAbout"), $("openResults")]) hide(e, false);
    $("film").classList.remove("bare"); hide($("film"), body.dataset.mode !== "ready"); hide($("go"), plain);
    if (away) $("line").textContent = TEXT.away; else if (app.stage < 0) $("note").textContent = TEXT.give;
  }

  /* ---------- from the news to the page ---------- */
  /* between the recordings and the person's own runs. The same 320 robots play both, so nobody jumps */
  function turn(own) {
    me.acting = own; scene = ""; app.stopPlaying(); app.endTour(); app.closeResults(true); if (app.team) app.closeTeam();
    $("stages").replaceChildren(); $("view").setAttribute("aria-label", PICTURED[+own]);
    app.R.forEach((r, i) => {
      r.film ??= { run: r.run, cheer: r.cheer };
      if (own) r.run = teams[i >> 2] ??= { own: true, stages: [], steps: [], passes: [] }; else Object.assign(r, r.film);
    });
    if (!own) { app.stage = -1; app.S3?.home(); } app.S3?.paint();
  }
  function show(next) {
    const before = view; view = { story: null, shown: -1, others: [], runs: [], ...next }; if (view.story !== before.story) heard = performance.now();
    if (view.kind !== "offline") last = view.kind;
    if (view.kind !== before.kind) hide(tip, true);
    const own = view.kind === "offline" ? me.acting || !!view.story : view.kind !== "example"; if (own !== me.acting) turn(own);   // while DevSquad is away, the picture stays
    const ended = view.runs.filter(over).slice(0, 100).reverse(), key = ended.map(r => `${r.id} ${r.state}`).join();
    if (key !== lights) { lights = key; rooms = ended; if (me.acting) app.S3?.paint(); }
    if (me.acting) act(); else if (view.kind !== before.kind) app.words();   // the recordings run by themselves
    panels();
  }
  /* Which shape: the one of the stage on show, the giant for an ending. The robots are at home when nothing is on show, before the first stage
     and after a run that stopped */
  function act() {
    const { story, shown } = view, end = ending(), out = story && shown >= 0 && !(end && story.state === "stopped");
    const id = !out ? "" : end ? "result" : story.stages[shown]?.stage;
    const i = STAGES.findIndex(s => s.id === id), key = i < 0 ? "home" : `${story.id} ${shown} ${id}`, news = key !== scene;
    if (news) { scene = key; app.stage = i; }
    app.words(); if (!news || !app.S3) return;
    /* a page only flies from an agent whose work was recorded before */
    const worked = new Set(i < 0 ? [] : story.stages.slice(0, shown).map(s => STAGES.find(x => x.id === s?.stage)?.lit));
    app.S3.act(i, { cheer: !!out && end && story.state === "proven", pass: (STAGES[i]?.pass || []).filter(([a]) => worked.has(a)) });
  }
  async function beat() {
    if (asleep()) { slept = true; return; }
    if (slept) { slept = false; heard = performance.now(); }   // what passed meanwhile is unknown until DevSquad's next answer
    if (!following) { if (me.acting) words(); return; }   // a check shows a view: only the time goes on
    const news = await follower.tick(); if (following && !asleep() && (listed || news.kind === "offline")) show(news);   // no list yet: nothing is known
  }

  /* ---------- My runs ---------- */
  function cross() {
    const b = el("button", { type: "button", className: "close", "aria-label": TEXT.close }); b.innerHTML = app.CROSS;   // a drawing of our own, no text
    b.onclick = () => app.team ? app.closeTeam() : app.closeResults(); return b;
  }
  function openRuns() {
    app.closeResults(true); if (app.team) app.closeTeam(); app.stopPlaying(); body.dataset.panel = "runs";
    const what = block(), ol = el("ol"), none = el("p", { className: "legend" }), table = el("div", { className: "table" }, none, ol);
    table.onclick = e => {
      const b = e.target.closest("[data-id]"); if (!b) return;
      app.closeResults(true); app.S3?.aim(); choose(b.dataset.id); main().focus({ preventScroll: true });
    };
    list.replaceChildren(el("header", {}, el("h2", { id: "runsName", tabIndex: -1, textContent: TEXT.mine }), cross(), what.root), table); list.hidden = false;
    rows = { what, ol, none, by: new Map() }; panels(); $("runsName").focus({ preventScroll: true }); app.S3?.aim();
  }
  function row(id) {
    const b = el("button", { type: "button", className: "row" }, el("i"), ...["what", "when", "took", "how"].map(c => el("span", { className: c })));
    b.dataset.id = id; return el("li", {}, b);
  }
  /* The panels follow the news in place, so nobody loses the row or the step they're on */
  function panels() {
    if (list.hidden) rows = null; if (!app.team) reading = null; if (reading) more(); if (!rows) return;
    const { what, ol, none, by } = rows, now = today(), known = new Set(view.runs.map(r => r.id)); what.set();
    put(none, listed ? TEXT.empty : TEXT.away); hide(none, view.runs.length > 0 || !view.kind);   // before the first list nobody knows whether there are runs
    for (const [id, li] of by) if (!known.has(id)) { li.remove(); by.delete(id); }
    view.runs.forEach((r, i) => {
      if (!by.has(r.id)) by.set(r.id, row(r.id));
      const li = by.get(r.id), [light, goal, day, took, how] = li.firstChild.children; if (ol.children[i] !== li) ol.insertBefore(li, ol.children[i] || null);
      light.className = over(r) ? r.state === "proven" ? "warm" : "cool" : "";
      put(goal, String(r.goal || r.id)); put(day, when(r.at, now)); put(took, duration(r.seconds)); put(how, outcome(r.state));
    });
  }

  /* ---------- the four agents, with what each one said ---------- */
  const who = name => TEAM.findIndex(t => t[0] === name);
  /* as the scene and the panel's own buttons in app.js want it: a step, who said it, and the page that was handed over just before */
  const beats = s => script(s).map(({ agent, text, from }) => ({ s: ["", agent, text], k: who(agent), page: from ? { from: who(from), to: who(agent) } : null }));
  function said(b, j, L) {   // the name stands once for everything an agent said in a row
    const e = el("button", { type: "button", className: L[j - 1]?.s[1] === b.s[1] ? "beat same" : "beat" }, el("b", { textContent: b.s[1] }),
      el("span", { textContent: app.tidy(b.s[2]) || TEXT.nothing }));
    e.dataset.b = j; e.style.setProperty("--c", b.k < 0 ? "#8a979f" : TEAM[b.k][2]); return el("li", {}, e);
  }
  function openCrew(run = teams[0]) {
    const s = view.story; if (!s || app.team) return;
    const L = beats(s), first = app.enter(run, L), title = String(s.goal || ""), day = dated(s.at, today()), what = block(), how = el("p", { className: "how" });
    const ol = el("ol", { className: "script", tabIndex: -1 }), play = button("run", "", "go"), back = button("leave", TEXT.back); play.hidden = back.hidden = false;
    play.onclick = app.playTeam; back.onclick = app.closeTeam; ol.onclick = e => { const b = e.target.closest("[data-b]"); if (b) app.jump(+b.dataset.b); };
    const head = el("header", {}, el("h2", { id: "teamName", tabIndex: -1, textContent: title || day, title }), cross(),
      ...(title ? [el("p", { textContent: day })] : []), how, what.root);
    $("team").replaceChildren(head, ol, el("footer", {}, play, back)); $("team").hidden = false; reading = { id: s.id, n: 0, ol, how, what };
    more(); app.S3?.aim(); app.step(view.kind === "live" ? L.length - 1 : 0, true); if (first) $("teamName").focus({ preventScroll: true });
  }
  /* New steps come below the old ones. What somebody is reading stays where it is */
  function more() {
    const s = view.story, same = s?.id === reading.id; reading.what.set(same); if (!same) return;   // the robots went on to another run: the header says which
    const reason = over(s) ? why(s) : ""; put(reading.how, [outcome(s.state), reason].filter(Boolean).join(". "));
    reading.how.title = reason; reading.how.classList.toggle("pass", s.state === "proven");
    const L = beats(s), n = reading.n; if (L.length <= n) return;
    reading.ol.append(...L.slice(n).map((b, j) => said(b, n + j, L))); reading.n = L.length; app.team.list = L; $("run").disabled = false;
    if (n && !app.reading.clock && app.reading.at < L.length - 1) put($("run"), TEXT.step);
  }

  /* ---------- the pointer: a robot stands for the run on show, a lit room for a finished one ---------- */
  const lit = i => view.kind === "live" || view.kind === "offline" || body.dataset.panel ? null : rooms[i] || null;
  const me = {
    acting: true, tag: `<p class="example">${TEXT.example}</p>`, words, example, main,
    play: () => view.kind === "replay" && !ending() ? leave() : replay(), escape: () => send("escape"),
    get quiet() { return view.kind === "idle" || view.kind === "example"; },   // time for the opening shot
    ready() { scene = ""; show(view); },
    rooms(paint) { for (let i = 0; i < 100; i++) paint(i, !rooms[i] ? LIGHT.none : rooms[i].state === "proven" ? LIGHT.proven : LIGHT.other); },
    click(robot, room) {
      if (!list.hidden) return app.closeResults(); if (app.team) return; if (robot && view.story) return openCrew(robot.run);
      const r = lit(room); if (r) { hide(tip, true); choose(r.id); }
    },
    hover(robot, room) {
      const r = robot && view.story ? null : lit(room); hide(tip, !r); if (!r) return !!robot && !!view.story && !app.team;
      put(tip.firstChild, String(r.goal || r.id)); put(tip.lastChild, `${outcome(r.state)}, ${when(r.at, today())}`);
      const [x, y] = app.S3.room(room), left = Math.min($("stage").clientWidth - tip.offsetWidth - 8, x - tip.offsetWidth / 2), top = y - tip.offsetHeight - 22;
      tip.style.transform = `translate(${Math.max(8, left).toFixed()}px, ${(top < 8 ? y + 34 : top).toFixed()}px)`; return true;
    },
    /* at most 30 pictures a second while DevSquad works, because the AI needs the machine more, and none that nobody sees */
    due(ms) {
      if (asleep()) return false; if (view.kind !== "live" && !view.runs.some(r => r.state === "running")) return true;
      if (ms < due - 2) return false; due = Math.max(due, ms - 8) + PICTURE; return true;
    },
    part: sec => view.kind === "replay" && !ending() && !calm.matches ? Math.min(1, sec * 1000 / HOLD) : 1,   // how full the bar of the stage on show is
    hooks: { view(v) { following = false; listed ||= v.kind !== "offline"; show(v); }, crew: () => openCrew() },   // for the checks
  };
  $("view").addEventListener("pointerleave", () => hide(tip, true));
  document.addEventListener("visibilitychange", beat);
  turn(true); setInterval(beat, 250); beat(); return me;
}
