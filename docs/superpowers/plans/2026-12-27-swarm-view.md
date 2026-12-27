# The Swarm inside DevSquad: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** DevSquad's window gets a Swarm view in which 320 robots act out the person's own run while it happens.

**Architecture:** DevSquad already records every step of a run in `.devsquad/flight_recorder/<id>.jsonl`. A small module turns that record into a story, and two routes serve it. The Swarm page moves into this repository and asks for the story once a second. The Studio shows the page in a frame in the office's place. The public page is the same files without DevSquad behind them.

**Tech Stack:** Python 3.10+ standard library, plain JavaScript modules, three.js r170 (shipped with the page), Playwright for checks run by hand.

**Spec:** `docs/superpowers/specs/2026-12-27-swarm-view-design.md`

## Global Constraints
- Starts from `main` with version 0.9.1 merged. Becomes version `0.10.0`.
- No runtime dependencies. Every new Python and JavaScript file starts with the project's copyright header.
- Commits carry only Sanjaydeep Gowrishankar's name.
- The page loads nothing from the internet.
- No red anywhere in a person's own run. Plain, short English.
- Every shape stands for a recorded step. Text from agents is shown as text, never as HTML.
- The line "320 robots act out this one run." is always visible during an own run.
- The public page keeps its 80 recordings, texts and look.
- `index.html`, `docs/index.html` and `devsquad/web/studio.html` stay identical (`tests/test_studio_page.py` checks it).

## Review Focus
1. The view is opened in the middle of a run: it shows the current step at once, not the run from its start. (Task 3)
2. The last line of a record is half written, or a record holds nonsense: it's skipped, and nothing breaks. (Task 1)
3. The task's text is very long or contains HTML: it's cut at 140 characters and shown as text. (Tasks 1 and 4)
4. DevSquad is stopped while the view is open: the page says so and goes on by itself when DevSquad is back. (Task 3)
5. A project with 500 recorded runs: the list answers in under half a second and holds the newest 100. (Task 1)

## Files
| File | What it's for |
| --- | --- |
| `devsquad/core/show.py` (new) | A run's record as a story |
| `devsquad/server/v7_api.py` | The two routes, for both servers |
| `devsquad/server/swarm_page.py` (new) | Serves the page's files with its own headers |
| `devsquad/web/swarm/` (new) | The page, moved from the dashcam project without its history |
| `devsquad/web/swarm/{pace,follow,words}.js` (new) | What to show now, what is going on, and the texts. No 3D in them |
| `devsquad/web/studio.html` | Menu entry, frame, sleeping office |
| `tools/swarm/` (new) | The Blender scripts and the browser checks, run by hand |
| `cloudflare/swarm/` (new) | The public page's settings |
| `tests/test_swarm_view.py`, `tests/js/*.test.mjs` (new) | Tests |

---

### Task 1: A run's record as a story

**Files:** Create `devsquad/core/show.py`. Test: `tests/test_swarm_view.py`.

**Interfaces:**
- Consumes: `FlightRecorder(root)`, `StagingDeck(root).load_task(id)` with `.status` and `.tdd["verdict"]`.
- Produces:
  - `runs(root: Path, limit: int = 100) -> List[Dict]`, newest first: `{"id", "goal", "state", "at", "seconds"}`
  - `story(root: Path, run_id: str) -> Optional[Dict]`: the same keys plus `"reason": str`, `"stages": [{"stage", "at", "try"}]`, `"steps": [{"at", "agent", "text"}]`
  - `state` is one of `running`, `silent`, `proven`, `unproven`, `stopped`. `SILENT_AFTER = 300.0`

The stages: PLANNING plan, TEST_DESIGN test, CODING code, VERIFYING and REVERIFYING check, HEALING fix, FRESH_REVIEW review, GIT_PREP pack. `try` counts the HEALING steps so far.

- [ ] **Step 1: Failing tests** in class `StoryTests`, with a helper `record(id, *actions, ago=0)` that writes events with `FlightRecorder`:
```python
def test_a_run_becomes_stages_in_the_order_they_happened(self):
    self.record("task-1", "PLANNING", "TEST_DESIGN", "CODING", "VERIFYING", "HEALING", "REVERIFYING")
    s = story(self.root, "task-1")
    self.assertEqual([(x["stage"], x["try"]) for x in s["stages"]], [("plan", 0), ("test", 0), ("code", 0), ("check", 0), ("fix", 1), ("check", 1)])
    self.assertEqual(s["state"], "running")
def test_the_outcome_comes_from_the_review_desk(self):
    for status, state in (("tested_green", "proven"), ("applied", "proven"), ("tested_red", "unproven"), ("unproven", "unproven")): ...
        self.assertEqual((s["state"], s["reason"]), (state, "The verdict."))
def test_a_finished_record_counts_as_running_until_its_outcome_is_saved(self): ...   # STAGED is recorded a moment before
def test_a_crash_is_stopped_with_its_reason(self): ...                               # RUN_FAILED
def test_five_minutes_without_news_is_silent(self): ...                              # ago=301
def test_a_half_written_line_and_a_foreign_file_are_skipped(self): ...
def test_a_long_goal_is_cut_at_140_characters(self): ...
def test_an_unsafe_id_is_none(self): ...                                             # "../x", "", 300 characters
def test_five_hundred_runs_answer_in_half_a_second_with_the_newest_hundred(self): ...
```
- [ ] **Step 2:** Run `cd tests && PYTHONPATH=.. python3 -m unittest test_swarm_view -v`. Expected: ImportError for `devsquad.core.show`.
- [ ] **Step 3:** Implement both functions. `runs` remembers finished runs by file name, size and time, so that asking again is cheap.
- [ ] **Step 4:** Run it again. Expected: OK.
- [ ] **Step 5:** Commit "feat: a run's record as a story".

### Task 2: The page and its news, from both servers

**Files:** Create `devsquad/server/swarm_page.py`, `devsquad/web/swarm/*`, `tools/swarm/blender/*`. Modify `devsquad/server/{server,fastapi_app,v7_api}.py`, `pyproject.toml` (package data). Test: `tests/test_swarm_view.py`.

**Interfaces:**
- Consumes: `runs`, `story`.
- Produces:
  - `GET /api/v7/swarm/runs` gives `{"runs": [...]}`. `GET /api/v7/swarm/runs/<id>` gives a story, or 404.
  - `GET /swarm/` gives the page, `GET /swarm` leads there. `swarm_page.page(path: str) -> Tuple[int, bytes, str]` and `swarm_page.HEADERS`.
  - Served by DevSquad, the page's body tag has the attribute `data-own`. On the public site it hasn't, and the page never asks for runs.

- [ ] **Step 1: Failing tests** in class `PageTests`, each for the standard server and, where FastAPI is installed, for that one too:
```python
def test_the_page_and_its_files_are_served(self): ...            # "/swarm/", app.js, scene.js, robot.json, pano.webp, archivo.woff2, three/three.module.min.js
def test_only_the_pages_own_files_are_served(self): ...          # "/swarm/../studio.html", "/swarm/%2e%2e/", "/swarm/nothing.js": 404
def test_the_studio_may_frame_it_and_nobody_else(self):
    self.assertIn("frame-ancestors 'self'", headers["Content-Security-Policy"]); self.assertEqual(headers["X-Frame-Options"], "SAMEORIGIN")
    self.assertEqual(studio_headers["X-Frame-Options"], "DENY")
def test_the_news_of_a_run(self): ...
def test_other_websites_get_nothing(self): ...                   # Origin: https://example.com gives 403
def test_the_page_asks_no_other_website_for_anything(self): ...  # no http(s) address in it except links and the licences
def test_the_package_brings_the_page_along(self): ...
```
- [ ] **Step 2:** Run them. Expected: 404 instead of 200.
- [ ] **Step 3:** Copy the page from the dashcam project's `design/swarm-film/web`, and `design/swarm-film/blender` to `tools/swarm/blender`. Copy files, not history.
- [ ] **Step 4:** Implement `page`, the routes and the headers. The page's policy is the public site's, with `frame-ancestors 'self'` instead of `'none'`.
- [ ] **Step 5:** Run them again, then the whole suite. Expected: OK.
- [ ] **Step 6:** Commit "feat: DevSquad serves the Swarm page and the news of each run".

### Task 3: What to show now

**Files:** Create `devsquad/web/swarm/{pace,follow,words}.js`, `tests/js/{pace,follow,words}.test.mjs`, `tests/test_swarm_js.py` (runs `node --test tests/js/`, and skips where Node is missing).

**Interfaces:**
- Consumes: the two routes.
- Produces:
  - `pace.js`: `HOLD = 4000`; `next(stages: string[], shown: number, since: number, now: number): number`
  - `follow.js`: `makeFollower(ask: (path) => Promise<object>)` with `tick(now): Promise<View>`, `follow(id)`, `replay(id)`. `View = {kind, story, shown, others}`, and `kind` is `example`, `idle`, `live`, `ended`, `replay` or `offline`
  - `words.js`: `line(stage, tryNo)`, `ending(state)`, `duration(seconds)`

The rule in `next`: before `HOLD` nothing changes. Then the next stage, if at most two are waiting. If more are waiting, the first `fix` among them, or else the last one. When nothing is shown yet (`-1`), the last one at once.

- [ ] **Step 1: Failing tests:**
```js
test("a shape stays for four seconds", () => { assert.equal(next(["plan", "test"], 0, 0, 3999), 0); assert.equal(next(["plan", "test"], 0, 0, 4000), 1); });
test("a view opened in the middle starts at the current step", () => assert.equal(next(["plan", "test", "code", "check"], -1, 0, 0), 3));
test("a show that is behind catches up", () => assert.equal(next(["plan", "test", "code", "check"], 0, 0, 5000), 3));
test("but it never leaves out a repair", () => assert.equal(next(["plan", "test", "code", "check", "fix", "check", "review"], 1, 0, 5000), 4));
test("no runs: the example. Runs, but none going on: idle", ...);
test("a new run is followed by itself, and a second one is offered, not shown", ...);
test("the ending comes only after the last stage was shown for four seconds", ...);
test("no answer: offline. It goes on when DevSquad is back", ...);
test("the headlines are the design's", () => { assert.equal(line("fix", 1), "A test failed. Alpha fixes the code, try 1 of 3"); assert.equal(ending("proven"), "Proven. Your change is ready for you"); /* and the other seven */ });
```
- [ ] **Step 2:** Run `node --test tests/js/`. Expected: module not found.
- [ ] **Step 3:** Implement the three modules. `follow` asks for the followed run once a second and for the list every three seconds.
- [ ] **Step 4:** Run it again, and `test_swarm_js`. Expected: OK.
- [ ] **Step 5:** Commit "feat: decide what the swarm shows during a run".

### Task 4: The page plays your own run

**Files:** Modify `devsquad/web/swarm/{app.js,index.html,style.css}`. Create `tools/swarm/check.js` from the existing layout and rough-use checks.

**Interfaces:**
- Consumes: `makeFollower`, `line`, `ending`, `duration`; `data-own`.
- Produces: `window.dashcam.view(View)` shows a view, for checks. To the Studio around it, the page sends `{devsquad: "review"}` or `{devsquad: "full"}` with `postMessage`.

- [ ] **Step 1: Failing browser checks** in `tools/swarm/check.js own`, with made-up views:
  - `live` at each of the eight stages: 320 robots are in the shape, the headline is the design's, the task and "320 robots act out this one run." are visible, the running time counts up, and nothing in the interface is red.
  - A goal of `<img src=x onerror=alert(1)>` appears as these characters.
  - `ended` proven: thumb up, and the button "Open the Review Desk". Unproven: hands on hips, and the reason. Stopped: the robots are home, and the reason.
  - `live` with the state `silent`: "No news since 14:32". `offline`: "DevSquad isn't answering. This goes on when it's back."
  - `idle` with 23 runs: 23 lit rooms, and a click on a lit room replays that run. `example`: "Example, not your runs".
  - A click on a robot shows the four agents with this run's steps.
  - Without WebGL, the same headlines appear in words. With reduced motion, no robot flies.
- [ ] **Step 2:** Run `node tools/swarm/check.js own`. Expected: every line fails.
- [ ] **Step 3:** Implement. For an own run, the cast is 80 teams of four that all carry the same story, and the rooms are the finished runs. "My runs" lists them with goal, time and outcome. During a run the page draws at most 30 pictures a second.
- [ ] **Step 4:** Run `own`, then `layout` for both kinds of page (18 screen sizes, plus 950 × 775 and 640 × 620 for the frame), then `public`, which compares every text of the public page with the files it's made from today (`design/swarm-film/web` in the dashcam project). Expected: nothing wrong.
- [ ] **Step 5:** Commit "feat: the swarm acts out your own run".

### Task 5: Inside DevSquad's window

**Files:** Modify `devsquad/web/studio.html` and its two copies. Test: `tests/test_studio_page.py`, `tools/swarm/check.js inside`.

**Interfaces:**
- Consumes: `/swarm/`, and the two messages.
- Produces: `openSwarm()` and `closeSwarm()` in the Studio; `window.__office3dSleep(asleep: boolean)`.

- [ ] **Step 1: Failing tests:** the menu has "Swarm" right after "Office HQ"; "Bug Swarm" appears nowhere, and "Bug fixer" does; messages are taken only from the frame itself and from the same address; `review` opens the Review Desk.
- [ ] **Step 2:** Run `test_studio_page`. Expected: three failures.
- [ ] **Step 3:** Implement. `openSwarm` puts a frame in the place of `.office-canvas-frame` and lets the office sleep: its loop stops, and `renderer.forceContextLoss()` gives its graphics memory back. `closeSwarm` removes the frame and wakes the office with `forceContextRestore()`. On `full`, the frame fills the whole window, and Escape or the same button brings the rest back. On `review`, the Review Desk opens. The menu, the top buttons and the chat stay.
- [ ] **Step 4:** Rename "Bug Swarm" to "Bug fixer" in the menus, `README.md` and `docs/STATUS.md`. The address `/api/bug-swarm` stays.
- [ ] **Step 5:** Run the tests and `check.js inside`: to the Swarm and back three times, the chat keeps its text, and the office is drawn again. Expected: OK.
- [ ] **Step 6:** Commit "feat: the Swarm in DevSquad's window".

### Task 6: Real runs, the public page and version 0.10.0

**Files:** Create `cloudflare/swarm/{wrangler.jsonc,_headers}`, `tools/swarm/real.py`. Modify `README.md`, `docs/STATUS.md`, `CHANGELOG.md`, version files. Test: `tests/test_cloudflare_site.py`.

- [ ] **Step 1:** `tools/swarm/real.py` starts `devsquad up`, a stand-in for the AI model and a browser, then runs four tasks: a clean one, one with a repair, one that isn't proven, and one that crashes. A fifth comes from the command line. It checks that each plays to its right ending without a touch.
- [ ] **Step 2:** Run it. Expected: five right endings. Fix what isn't right, each with a test in the task that owns the code.
- [ ] **Step 3:** Failing test: the public page's settings contain no script, its files stay within the free plan's limits, and its headers forbid framing. Then add the settings. **Putting it online stays a separate step that needs Sanjaydeep's yes.**
- [ ] **Step 4:** README with two pictures from `real.py`, STATUS, CHANGELOG with the known limits, and version `0.10.0`.
- [ ] **Step 5:** Run the whole suite, all browser checks, and a fresh installation that opens `/swarm/`. Expected: OK.
- [ ] **Step 6:** Commit "release: v0.10.0" and push the branch.
- [ ] **Step 7:** On Sanjaydeep's Mac: the same task with the view open and closed, three times each. With the view open it may take at most a tenth longer.
