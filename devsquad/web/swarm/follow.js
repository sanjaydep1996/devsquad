/* Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
   Licensed under the MIT License. See LICENSE in the project root. */
/* What is going on, and which run is on show. The page calls tick() a few times a second and draws the view it gets:
   { kind, story, shown, others, runs }. shown counts the story's stages from 0: -1 is before the first, stages.length is the ending.
   ask("runs") and ask("runs/<id>") reject when nobody answers, and give null when there's no such run. time() is the page's clock, in milliseconds. */
import { HOLD, next } from "./pace.js";

const LIST_EVERY = 3000, STORY_EVERY = 1000, RETRY = 3000, FRESH = 10000, RUN_ID = /^[A-Za-z0-9_-]{1,80}$/;
const going = r => r.state === "running", over = r => !going(r) && r.state !== "silent";

export function makeFollower(ask, time) {
  let runs = [], offline = false, stale = false, listDue = 0, storyDue = 0, listing = false, telling = false;
  // The run that's wanted. mode is "live" or "replay", and null until the story of a chosen run says which. pick counts the changes of run.
  let id = null, mode = null, story = null, shown = -1, since = 0, pick = 0, choices = 0, chosen = false;   // chosen: no list asked since the choice has come yet
  /* Runs that began just now: the list before didn't have them, and it was asked for at most ten seconds earlier by the page's own clock. Or DevSquad says that
     the run is at most ten seconds old: a page without a graphics card stands still for seconds, and may ask too rarely to know by itself. It's settled when a
     run is first seen, and it holds while the run waits behind the last ending. A run that began long ago, during a sleep or an outage, isn't one of them:
     the page's clock may have stood still meanwhile, but DevSquad's hasn't, so what it says about the run's age counts more. */
  const met = new Set(), fresh = new Set();
  let heard = -Infinity;   // when the last list was asked for. It says what was so then, however long its answer took
  let begun = false;       // whether the run that's wanted is followed by itself and began just now
  let picture = { id: null, kind: "example", story: null, shown: -1 };   // what was on show last
  const offered = new Set();   // the person decides whether to see them: they're never followed by themselves

  const offer = which => runs.forEach(r => { if (r.state !== "silent" && r.id !== id && which(r)) offered.add(r.id); });
  /* What started before the last news of the live run on show is on offer, both as one list has them. Without times, everything is.
     When the list doesn't have that run any more (its record is gone, or 100 newer ones pushed it out), nothing can be compared, so nothing is. */
  const offerOlder = () => { const a = runs.find(r => r.id === id); if (a) offer(r => !(r.at > a.at + a.seconds)); };
  const put = (to, as) => { pick++; stale = false; id = to; mode = as; story = null; shown = -1; storyDue = 0; begun = as === "live" && fresh.has(to); };

  async function question(path) {   // { answer }, or null when nobody answers
    try { const answer = await ask(path); offline = false; return { answer }; }
    catch { offline = true; stale = !!story && !over(story); listDue = storyDue = time() + RETRY; return null; }
  }

  async function askList() {
    if (listing || time() < listDue) return;
    listing = true; listDue = time() + LIST_EVERY;
    const asked = choices, when = time(), list = (await question("runs"))?.answer;
    listing = false;
    if (!Array.isArray(list?.runs)) return;
    runs = list.runs.filter(r => r && typeof r.id === "string");
    const took = time() - when, age = r => (list.now - r.at) * 1000;   // as DevSquad has it: when it answered, so at most that long ago
    const isNew = r => age(r) + took <= FRESH || (time() - heard <= FRESH && !(age(r) >= FRESH + took + 1000));   // a second of grace: the two look at the time in different moments
    for (const r of runs) if (!met.has(r.id)) { met.add(r.id); if (heard > -Infinity && isNew(r)) fresh.add(r.id); }
    heard = when;
    if (chosen && asked === choices) { chosen = false; offer(going); }   // whatever is going on by now ran before the choice, or as good as
    if (runs.some(going)) offer(over);   // what came to its end while another was going on only lights its room
  }

  async function askStory() {
    if (!id || telling || time() < storyDue || (story && over(story))) return;   // an ended run has no more news
    telling = true; storyDue = time() + STORY_EVERY;
    const mine = pick, got = await question(`runs/${id}`);
    telling = false;
    if (!got || mine !== pick) return;   // no answer, or it's about a run that isn't wanted any more
    const answer = got.answer;
    if (answer === null) { runs = runs.filter(r => r.id !== id); put(null, null); }
    else if (Array.isArray(answer?.stages) && typeof answer.state === "string") { story = answer; stale = false; mode ??= over(story) ? "replay" : "live"; }
  }

  /* Which run is followed by itself: a new one that's going on, or else the newest that was over before the page could see it. That one pulls nothing away:
     what's on show comes to its end first */
  function decide() {
    if (offline || chosen) return;   // nothing is followed before it's known what the person turned away from
    const done = !id || story?.state === "silent" || (story && shown === story.stages.length && time() - since >= HOLD);
    if (mode === "live") offerOlder();   // and what isn't on offer began after this run's last news
    if (!done && mode !== "replay") return;
    const free = runs.filter(r => r.id !== id && !offered.has(r.id)), found = free.find(going) ?? (done ? free.find(r => over(r) && fresh.has(r.id)) : null);
    if (!found) return;
    if (id) offered.add(id);   // left for a newer one: a silent run may speak again, but then it's the person who decides
    put(found.id, "live"); offerOlder();
  }

  function advance() {
    if (offline || stale || !story) return;
    const n = story.stages.length, ended = over(story), now = time();   // by now, and not when the news was asked for: the answer can take a while
    let to = Math.min(shown, ended ? n : n - 1);
    if (ended && (n === 0 || (to === n - 1 && now - since >= HOLD))) to = n;
    else if (to < n) {
      const names = story.stages.map(s => s?.stage);
      to = next(mode === "replay" ? names.slice(0, to + 2) : names, to, since, now, begun);   // a replay sees one stage ahead, so it leaves none out
    }
    if (to !== shown) { shown = to; since = now; }
  }

  /* The person's choice. A run that has ended is replayed, one that hasn't is followed. */
  function choose(wanted) {
    const to = typeof wanted === "string" && RUN_ID.test(wanted) ? wanted : null;
    if (id && id !== to) offered.add(id);   // left by the person, whatever its state says just now
    if (!story || to !== id) put(to, null);
    else if (over(story)) { mode = "replay"; shown = -1; }   // on show already: once more from the start
    offered.delete(to); offer(r => to || going(r));   // whoever picks a run knows of those that are over, too
    choices++; chosen = true; listDue = 0;
  }

  function view() {
    // While the wanted run's first answer is on its way, or DevSquad is away, the last picture stays
    const away = offline || stale;   // DevSquad may have been killed meanwhile, so what was known about a run counts again only when its own news has come
    if (!away && !(id && !story)) {
      const kind = !story ? (runs.length ? "idle" : "example") : mode === "replay" ? "replay" : shown === story.stages.length ? "ended" : "live";
      picture = { id, kind, story, shown };
    }
    const { kind, story: onShow, shown: at } = picture;
    return { kind: away ? "offline" : kind, story: onShow, shown: at, others: runs.filter(r => r.state === "running" && !(onShow && r.id === picture.id)), runs };
  }

  return {
    follow: choose,
    replay: choose,   // the same choice: the run's own state says whether there's something to follow or to replay
    stop: () => choose(null),   // leaves whatever is on show. A run that's still going on stays on offer
    async tick() { await askList(); decide(); await askStory(); advance(); return view(); },
  };
}
