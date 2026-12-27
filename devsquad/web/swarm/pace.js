/* Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
   Licensed under the MIT License. See LICENSE in the project root. */
/* Which stage the swarm shows next. Steps of a run can come faster than 320 robots can make a shape a person can read. */
export const HOLD = 4000;   // how long a shape stays, in milliseconds

/* stages: the names so far. shown: the one on show, -1 before the first. since: when it came up. Gives the one to show now.
   begun: the run began while the page was open, and the page only noticed it a little late */
export function next(stages, shown, since, now, begun = false) {
  const last = stages.length - 1;
  if (shown < 0 && !begun) return last;   // just opened: the current step, not the run from its start
  if ((shown >= 0 && now - since < HOLD) || shown >= last) return shown;
  if (last - shown <= 2) return shown + 1;
  const fix = stages.indexOf("fix", shown + 1);   // behind: catch up, but a repair is never left out
  return fix < 0 ? last : fix;
}
