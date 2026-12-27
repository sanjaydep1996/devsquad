/* Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
   Licensed under the MIT License. See LICENSE in the project root. */
/* How long DevSquad may take for an answer. Only the time in which the page is awake counts: after a sleep, or when the whole browser stood still,
   the answer is there already and only waits to be read. A question that got lost meanwhile is asked once more. */
const PATIENCE = 10, LOOK = 1000, STILL = 3000;   // ten looks at the clock, one a second. More than three seconds between two of them: nobody was awake

/* get(path, signal) asks DevSquad. now() goes on during a sleep, and performance.now() doesn't everywhere */
export function makeAsk(get, { now = () => Date.now(), every = (tell, ms) => { const t = setInterval(tell, ms); return () => clearInterval(t); } } = {}) {
  return async function ask(path, again = true) {
    const stop = new AbortController(); let left = PATIENCE, seen = now(), still = false;
    const look = () => { still ||= now() - seen > STILL; seen = now(); }, end = every(() => { look(); if (!--left) stop.abort(); }, LOOK);
    try { return await get(path, stop.signal); }
    catch (e) { look(); if (still && again) return ask(path, false); throw e; }
    finally { end(); }
  };
}
