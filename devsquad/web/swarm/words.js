/* Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
   Licensed under the MIT License. See LICENSE in the project root. */
/* The texts about a person's own run: the headline of each stage, of each ending, and the times. */
const LINES = new Map([["plan", "Apex plans your task"], ["test", "Gamma writes a test that has to fail first"], ["code", "Alpha writes the code"],
  ["check", "Gamma runs all your tests"], ["fix", "A test failed. Alpha fixes the code"], ["review", "Apex reads the change with fresh eyes"], ["pack", "Delta packs it up for you"]]);
const ENDINGS = new Map([["proven", "Proven. Your change is ready for you"], ["unproven", "Not proven"], ["stopped", "The run stopped before its end"]]);

/* DevSquad can be set to more than three tries, so from the fourth on no highest number is named */
export const line = (stage, tryNo) => (LINES.get(stage) ?? "") + (stage === "fix" ? `, try ${tryNo}${tryNo > 3 ? "" : " of 3"}` : "");
export const ending = state => ENDINGS.get(state) ?? "";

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
