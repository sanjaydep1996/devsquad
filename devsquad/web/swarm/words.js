/* Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
   Licensed under the MIT License. See LICENSE in the project root. */
/* The texts about a person's own run: the headline of each stage, of each ending, and the times. */
const LINES = new Map([["plan", "Apex plans your task"], ["test", "Gamma writes a test that has to fail first"], ["code", "Alpha writes the code"],
  ["check", "Gamma runs all your tests"], ["fix", "A test failed. Alpha fixes the code"], ["review", "Apex reads the change with fresh eyes"], ["pack", "Delta packs it up for you"]]);
const ENDINGS = new Map([["proven", "Proven. Your change is ready for you"], ["proven applied", "Proven, and applied"], ["proven rejected", "Proven, and rejected"],
  ["unproven", "Not proven"], ["unproven applied", "Not proven, but applied"], ["unproven rejected", "Not proven, and rejected"], ["stopped", "The run stopped before its end"]]);

/* DevSquad can be set to more than three tries, so from the fourth on no highest number is named */
export const line = (stage, tryNo) => (LINES.get(stage) ?? "") + (stage === "fix" ? `, try ${tryNo}${tryNo > 3 ? "" : " of 3"}` : "");
/* decision: what a person did with the change, "applied" or "rejected". Anything else means that it's still waiting */
export const ending = (state, decision) => ENDINGS.get(`${state} ${decision}`) ?? ENDINGS.get(state) ?? "";

export function duration(seconds) {
  const s = Number.isFinite(seconds) && seconds > 0 ? Math.floor(seconds) : 0, two = n => String(n).padStart(2, "0"), h = Math.floor(s / 3600), m = Math.floor(s / 60) % 60;
  return `${h ? `${h}:${two(m)}` : m}:${two(s % 60)}`;
}

/* The seconds the shown stage took: until the next one began, or until the run's last news for the last one */
export function spent(story, shown) {
  const stage = story?.stages?.[shown];
  if (!stage) return 0;
  return Math.max(0, (story.stages[shown + 1]?.at ?? story.seconds) - stage.at) || 0;
}

export const TEXT = {
  acts: "320 robots act out this one run.", task: "Your task:", replay: "Replay:", example: "Example, not your runs", loading: "The city is loading.",
  give: "Give DevSquad a task in the chat, and your own run plays here.",
  idle: "Give DevSquad a task, and watch it happen",
  rooms: "Each lit room is one of your finished runs.", starting: "DevSquad is starting",
  away: "DevSquad isn't answering. This goes on when it's back.", empty: "No runs yet. Give DevSquad a task in the chat.",
  desk: "Open the Review Desk", open: "Open DevSquad", last: "Play my last run", again: "Play again", stop: "Stop", play: "Play", other: "Show the other run",
  mine: "My runs", full: "Full screen", close: "Close", crew: "See what each agent did", step: "Play this run", back: "Back to the swarm",
  nothing: "Said nothing about this.", all: "All four",
  picture: "An office by a reflecting pool at sunrise. 320 robots stand on its terraces and act out your run in front of it. " +
    "The headline, the stages and My runs say the same in words." };
const OUTCOMES = new Map([["proven", "Proven"], ["unproven", "Not proven"], ["stopped", "Stopped"], ["silent", "Silent"], ["running", "Going on"]]);
export const outcome = state => OUTCOMES.get(state) ?? "";

/* ---------- times of day, as the reader's own clock has them. `at` and `now` are seconds since 1970 ---------- */
const MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(" ");
const date = at => { const d = new Date(typeof at === "number" ? at * 1000 : NaN); return isNaN(d) ? null : d; };
const day = (at, now) => { const d = date(at), n = date(now); return n && d.toDateString() === n.toDateString() ? "today" : `${d.getDate()} ${MONTHS[d.getMonth()]}`; };
export const clockTime = at => { const d = date(at); return d ? [d.getHours(), d.getMinutes()].map(n => String(n).padStart(2, "0")).join(":") : ""; };
export const when = (at, now) => date(at) ? `${day(at, now)} ${clockTime(at)}` : "";
export const dated = (at, now) => date(at) ? `Your run ${day(at, now).replace(/^(?=\d)/, "on ")} at ${clockTime(at)}` : "Your run";

/* What the stage's agent said last in it. The words of someone else count only when that agent said nothing. -1 is the time before the first stage */
const AGENT = new Map([["plan", "Apex"], ["test", "Gamma"], ["code", "Alpha"], ["check", "Gamma"], ["fix", "Alpha"], ["review", "Apex"], ["pack", "Delta"]]);
export function said(story, shown) {
  const stages = Array.isArray(story?.stages) ? story.stages : [], from = shown < 0 ? -Infinity : stages[shown]?.at, to = stages[shown + 1]?.at ?? Infinity;
  const there = (Array.isArray(story?.steps) ? story.steps : [])
    .filter(s => s && typeof s.text === "string" && s.text && s.at >= from && (s.at < to || s.at === from));   // two stages can begin in the same moment
  return (there.findLast(s => s.agent === AGENT.get(stages[shown]?.stage)) ?? there.at(-1))?.text ?? "";
}

/* What a person decided about the change of the run on show. That can happen after the run's end, and then only the list knows */
const DECISIONS = ["applied", "rejected"];
export function decided({ story, runs }) {
  const listed = Array.isArray(runs) && story ? runs.find(r => r?.id === story.id)?.decision : "";
  return [listed, story?.decision].find(d => DECISIONS.includes(d)) ?? "";
}

/* What the four agents said, one after another: { agent, text, begins }. begins: which of the run's stages began with this step, or -1 */
export function script(story) {
  const stages = (Array.isArray(story?.stages) ? story.stages : []).filter(Boolean).map(s => ({ at: s.at, agent: AGENT.get(s.stage) })); let next = 0;
  return (Array.isArray(story?.steps) ? story.steps : []).filter(Boolean).map(({ at, agent, text }) => {
    while (stages[next]?.at < at) next++;   // a stage whose own step is missing
    const stage = stages[next], begins = !!stage && stage.at === at && stage.agent === agent ? next++ : -1;
    return { agent: String(agent ?? ""), text: typeof text === "string" ? text : "", begins };
  });
}

/* Who hands a page to whom when stage i of this run begins: [[from, to], ...]. The swarm and the four agents in front take it from the same table, the
   page's own list of stages. A page only comes from an agent whose work was recorded before */
export function handed(story, i, table) {
  const stages = Array.isArray(story?.stages) ? story.stages : [], of = s => table.find(x => x.id === s?.stage), worked = new Set(stages.slice(0, Math.max(0, i)).map(s => of(s)?.lit));
  return (of(stages[i])?.pass ?? []).filter(([from]) => worked.has(from));
}

/* Why it ended like this, in the run's own words. The page says "Proven" already, so the reason needn't */
export const why = story => String(story?.reason ?? "").replace(/^Proven: (.)/, (_, c) => c.toUpperCase());

/* Everything the page says beside the picture: { line, note, time }. since: the seconds that passed since DevSquad's last answer */
export function tell({ kind, story, shown, runs }, since = 0) {
  const say = (line, note = "", time = "") => ({ line, note, time });
  if (kind === "offline") return say(TEXT.away);
  if (kind === "example") return say("", TEXT.give);
  if (!story) return say(TEXT.idle, TEXT.rooms);
  const { state, stages } = story;
  if (shown >= stages.length) return say(ending(state, decided({ story, runs })), state === "proven" ? `${why(story)} It took ${duration(story.seconds)}.`.trim() : why(story));
  const line_ = shown < 0 ? TEXT.starting : line(stages[shown]?.stage, stages[shown]?.try);
  if (kind === "live" && state === "silent") return say(line_, `No news since ${clockTime(story.at + story.seconds)}`);
  const going = kind === "live" && state === "running" && shown === stages.length - 1, took = spent(story, shown) + (going ? since : 0);
  return say(line_, said(story, shown), shown < 0 ? "" : going ? `${duration(took)} so far` : took >= 1 ? duration(took) : "");
}
