# DevSquad: what works today

Checked against the code on 24 Dec 2026 (version 0.8.1), and again for everything that changed on 26 Dec 2026 (version 0.9.0) and 27 Dec 2026 (versions 0.9.1 and 0.10.0). This page says what each part really does, how it was checked, and where it stops. When the README and this page disagree, this page is right; please open an issue.

## How to read the status

| Status | Meaning |
| --- | --- |
| **Works** | Runs on your project and reports what really happened. Tests exercise it. |
| **Works, needs a model** | Runs for real, but without a local model (Ollama, vLLM or another server on your computer) the agents write template text, and the run is marked unproven. |
| **Partial** | Does real work, but less than its name suggests. The row says what's missing. |
| **Simulation** | Practice only. It never runs anything on your project. |
| **Demo only** | A public page to look at: no server, so nothing runs. |

Two rules hold everywhere (see `tests/test_honest_results.py`):

1. **No evidence, no pass.** A check that ran nothing says "not run", "not scanned", "not checked" or `UNKNOWN`. It never reports a pass, a perfect score or `LOW` risk.
2. **A failure never rolls up into a pass.** A change is *proven* only when its test failed before the change and the whole suite passed after it, with at least one test run.

## The core loop

| Part | Status | What it really does | Checked by |
| --- | --- | --- | --- |
| Relay (`devsquad task`, **Run a relay**) | Works, needs a model | Gamma writes the test first, and it must fail on today's code. Alpha then writes code until the whole suite passes, in a throwaway copy of your project. A run where no tests ran is *unproven*, not green, also with `npm test`, Jest, Vitest, Mocha, Go and Cargo, and so is a run in which every test was skipped. Three cases can't be told apart: Node counts a test file without a single `test()` as one passing test, because a plain script with assertions is a test there. Go without `-v` says the same about a skipped test as about one that passed. Jest and Vitest call a test file without a test a failed one, so it counts as a test that failed, but such a change is never proven. Without a named file, the change goes into `src/feature.py` or `src/feature.js`; the chat has no way to name one. Tests that are already there are never replaced, and if the suite was failing before the change, the run says so. | `test_proven_tdd.py`, `test_relay.py`, `test_honest_results.py`, `test_ran_nothing.py`, `test_runner_detection.py`, `test_swarm_loopholes.py` |
| Which AI model (`DEVSQUAD_MODEL`, `--model`) | Works | Takes a model that is installed in Ollama: `qwen2.5-coder:7b`, else another coding model, else another one that writes text, the bigger first. Never an embedding or image-only model by itself, and never one that Ollama runs on its own servers, not even when you name it: DevSquad says why and sends nothing. It knows them by `-cloud` or `:cloud` in the name and by Ollama's own list. A model you name is never swapped: when it isn't there, the error says how to get it. Chosen again at the start of every run, never in the middle of one. Checked with a stand-in for Ollama, not with real models. | `test_model_choice.py` |
| Lock on test runs | Works on Linux and macOS. Not on Windows | Tests that run in the throwaway copy can write only there and reach nobody, and neither can the programs they start. The operating system holds the lock (Landlock and a private network or a socket filter; Seatbelt). A run that can't be locked although the computer can do it doesn't start. A locked test can still read your files, change permissions, on Linux use socket files such as Docker's, and on a Mac connect to programs on the same computer. | `test_locked_runs.py`, on Linux and on a Mac in CI |
| Throwaway copy | Works | Holds your project and its installed packages, so what a test writes in the copy never reaches the real ones. Without disk space for the packages it links the real folders. Either way, if a real package changed during the run, the change is *unproven* and the files are named. Secret values in `.env` files become placeholders and are blanked out of test output. The rule goes by the setting's name and the value's shape, so a short secret under a harmless name is missed, and so is a secret in any other file. Tests can still use the network and reach files outside the copy. | `test_sandbox_real_files.py`, `test_proven_tdd.py` |
| Review Desk (apply, rollback) | Works | Changes wait as diffs. Apply and rollback check every file first and refuse if you've edited one since. Rollback restores changed files and deletes the ones the change created. A damaged task file is skipped and named, not fatal. Unproven and still-failing changes are refused unless you force them (`--force`, or confirm in the Studio). A run that hasn't finished, or was cut off, has no change yet, so that's refused either way. The badge says PROVEN, FAILING, UNPROVEN or NOT TESTED. | `test_staging.py`, `test_proven_tdd.py`, `test_honest_results.py` |
| Fix failing tests (`devsquad fix`) | Works, needs a model | The real failure is the red evidence. Only the code it points at is changed, never the tests. | `test_fix_failing.py` |
| Bug fixer | Works, needs a model | Runs the relay's proven flow with the bug report as reference: a reproduction test that must fail, then a fix. Until this branch it staged a stub that replaced the target file and an `assertTrue(True)` "repro". | `test_features.py` |
| Several DevSquads on one project (`devsquad swarm`) | First version | One shared board on the project's git server. A card and its files are claimed in one all-or-nothing push, renewed during the work, and free again when a computer goes silent. Each card is built in a clean copy of the newest main branch, and the branch and the claim are handed in together. Tried with a local git server: on DevSquad's own code with a stand-in model, and in a stress test with 8 DevSquads, 24 cards on 6 files, wrong clocks and computers that die. Not yet with GitHub, a real model or real people. | `test_claims.py`, `test_team.py`, `test_swarm_loopholes.py` |
| Skill: split a request into cards (`swarm-skills/`) | First version | Instructions for Claude, not for DevSquad's own agents. A script checks the plan: no two cards of a wave on one file or test, no passwords, nothing added twice, no wave before the earlier one is done. One plan was carried through both waves with two DevSquads, a local git server and a stand-in model. How well Claude splits other requests hasn't been measured yet. | `test_swarm_skills.py` |
| Command guard | Works | Blocks `rm -rf`, `git reset --hard`, every `git push`, publishing (`npm`, `twine`, `mvn deploy`, `docker push`, ...), deploys (`kubectl`, `terraform apply`, ...), `curl \| sh` and similar in the commands DevSquad runs; logs them. It reads commands, not code: a test that deletes files itself isn't stopped. | `test_command_guard.py` |
| Studio terminal | Works (short list) | Runs `test`, `git status`, `blast` and `audit` on your project and shows the real output. Anything else is refused: it isn't a shell. Arrow keys, Home and Delete do nothing in it, and Ctrl+C drops the line you're typing. Same commands over HTTP and over the FastAPI WebSocket. Until this branch it printed canned "100% PASS" results. | `test_honest_results.py` |
| Fresh-eyes reviewer | Works, needs a model | Sees only the goal and the diff. With templates it says it was skipped. | `test_fresh_review.py` |

## Quality tools

| Part | Status | What it really does | Checked by |
| --- | --- | --- | --- |
| Blast radius | Partial | Traces **Python imports** to find files that import the changed files (default: what you changed in git). Other languages aren't analyzed and are listed as such. Nothing analyzable gives `UNKNOWN`, not `LOW`. | `test_honest_results.py` |
| Security vault | Works (pattern scan) | Regex rules for secrets, unsafe DOM sinks, shell injection and some OWASP patterns, with a 0–100 score. **Not a penetration test.** With no files to read it says `NOT_SCANNED`. | `test_v2_features.py`, `test_honest_results.py` |
| Visual QA | Partial | Four checks on the text of the project's `index.html`: tap-target size, icon-button labels, image dimensions and mobile overflow. It doesn't render the page and isn't a WCAG 2.1 AA audit. No `index.html` means not checked. | `test_v3_features.py`, `test_honest_results.py` |
| Flaky test chamber | Works | Runs your real test command 5–50 times with different `PYTHONHASHSEED`s and shows which runs failed. | `test_flaky_real.py` |
| Git bisect | Works | Runs your test command on past commits in a scratch worktree. Your branch and working tree are never touched. | `test_v4_features.py`, `test_audit_fixes.py` |
| Code review agent | Works | Pattern rules on the added lines of a diff, each naming its field guide. | `test_review_loop.py` |
| Contract drift | Works | Matches frontend calls to backend routes by method and path, not by request or response fields. | `test_workspace_contracts.py` |
| Licences & SBOM, UAE data guard | Works | Read installed packages' licences; checksum-checked Emirates IDs and IBANs. | `test_v7_features.py`, `test_v7_wiring.py` |

## The rest of the Studio

| Part | Status | What it really does | Checked by |
| --- | --- | --- | --- |
| Swarm (your own run, acted out by 320 robots) | Works | Reads what DevSquad records about a run, also one from the command line, and shows one shape for each recorded step, at least four seconds each. When it falls behind it leaves out steps, but never a repair of the run on show. The ending is the Review Desk's: proven, not proven, or stopped. A run that begins and ends while another one is going on only lights its room, and when several end while one is being shown, only the newest is played after it. When DevSquad itself is stopped in the middle of a run, the page says so, goes on by itself, and shows that run as stopped as soon as DevSquad is back: a run holds a lock of the operating system for as long as it lives. A run that is only slow says after five minutes that there's no news, and so does a cut-off one from an older version, from another computer, or on a disk that keeps no locks. DevSquad knows the computer by its name in the network, so when that changes after a run was cut off (a Mac in another network, a container that is started again), the five minutes count too. That lock hasn't been tried on Windows. Without a graphics card the whole window is slow while the Swarm is open: typing in the chat took about a second for each letter in our tests. Without 3D it tells the same in words. Tried with real runs, real tests and a stand-in for the AI model, in Chromium on Linux without a graphics card. Opened in Chrome on a Mac too, but no run has been watched there, and nobody has measured there how smooth it is or how much it slows a run down. Not yet tried with a real model, in Safari or Firefox, or on Windows. | `test_swarm_view.py`, `test_killed_runs.py`, `test_swarm_js.py`, `test_swarm_real.py`, and by hand `tools/swarm/check.js` and `tools/swarm/real.py` |
| Merge arena | Partial | Finds conflicts with Python's AST and combines both sides' imports. Where both changed the same function or lines, it keeps **one version whole** and names the dropped side (`NEEDS_REVIEW`). Only syntax is checked. A real line-level three-way merge isn't built yet. | `test_v2_features.py` |
| Chaos Lab | Simulation | Simulated faults and template resilience patches. Nothing runs or is applied, so nothing is verified. | `test_v2_features.py` |
| Local model router | Works | Lists the models Ollama or vLLM serve on this computer. It never calls a cloud model, and with none found it says agents use templates. "Savings" is an estimate: local tokens priced at frontier API rates. | `test_v2_features.py`, `test_endpoints.py` |
| MCP desk hub | Works | Four tools (`run_test_suite`, `ast_blast_radius`, `flaky_stress_runner`, `security_audit`) do the real work on your project. Until this branch they returned fixed answers. | `test_honest_results.py` |
| Memory lake | Partial | Collects conventions from `CLAUDE.md`, `.cursorrules` and Aider into `.devsquad/memory.json` for you to see. That file isn't sent to the agents yet. They read `CLAUDE.md`, `.cursorrules` and `AGENTS.md` directly, plus the rules you teach on the Review Desk. | `test_memory.py`, `test_knowledge.py` |
| Worktree manager | Partial | Can create, list and remove task worktrees, but relays don't use it: each run's tests use a throwaway copy of the project. **Ship** uses its own worktree. | `test_worktree.py` |
| ADR publisher | Works (template) | Writes an ADR from the fields you give. The OpenAPI extractor and changelog generator exist as functions, but nothing in the Studio or CLI calls them yet. | `test_v3_features.py` |
| Roadmap projector | Partial | Turns a PRD's headings and bullets into tasks, an order and a Mermaid graph. Token numbers are estimates. It doesn't dispatch anything. | `test_v3_features.py` |
| Workshop (board, plan then build, new app, DevOps desk, setup, research, teach, ship) | Works; plans and research need a model to go beyond templates | See the README sections. | `test_v5_features.py`, `test_review_loop.py`, `test_knowledge.py` |
| Standups, test data | Works | Built from commits, the board and recorded runs; seeded fake data. | `test_v7_features.py` |
| Alerts | Works, partly checked | Slack, Discord, Telegram and desktop. Tested against a fake webhook: no real message has been sent in the tests. | `test_v7_features.py`, `test_v7_wiring.py` |
| Flight recorder, replay, post-mortems | Works | Only what was recorded: a run of an older version recorded no model, so its replay names none. A post-mortem says when the cause isn't known. | `test_replay.py`, `test_v4_features.py` |

## Servers and pages

| Part | Status | Notes |
| --- | --- | --- |
| `devsquad up` (standard library server) | Works | The full Studio. |
| `devsquad up --fastapi` | Partial | 15 routes of the standard server are missing (`/api/dispatch`, `/api/spawn`, `/api/pipeline`, `/api/apply`, `/api/rollback`, `/api/tasks`, `/api/task`, `/api/stream`, `/api/events`, `/api/blast-radius`, `/api/bug-swarm`, `/api/memory`, `/api/memory/ingest`, `/api/sessions`, `/api/worktrees`), so Run a relay, tasks in the chat, the Review Desk and live events don't work there. The chat and the relay window say so when they get a task, and the Review Desk names the command that shows the change in a terminal. The Swarm opens, and shows runs from the command line and the task board. Use `devsquad up` for the full Studio. Its tests now run in CI (they used to be skipped). |
| 3D office look (Blender) | Works | Furniture, floors, facades, rooftops and the tall tower come from `tools/blender/build_office_city.py`. Checked in Chromium by day and night, with `?blender=off`, at phone size and with a file missing (the built-in look stays). The camera stays out of solid things and the fish never overlap anything: checked by scripted zooms and walks, and 5 simulated minutes of swimming. Not checked on a real phone or GPU. |
| [DevSquad Swarm page](https://devsquad-swarm.sanjaydeep22ai.workers.dev) | Demo only | Replays 80 recorded runs as a 3D scene. The AI's answers in them were scripted. Its smoothness hasn't been measured on real phones. Its settings are in `cloudflare/swarm`. From its next publishing on, it's made from the same files as the Swarm in DevSquad. |
| Studio as a public website | Demo only, not online at the moment | Set up in `wrangler.jsonc`. The office, the panels and the Swarm load, but with no server nothing runs. Panels say "not connected" instead of showing results, and the Swarm plays the 80 recordings. |

## How this is checked

```bash
python3 -m unittest discover tests -v            # standard library only
pip install -e ".[server]" "starlette[full]"     # then again with FastAPI: nothing may be skipped
python3 -m unittest discover tests -v
```

The Swarm is also checked in a real browser, by hand, because that takes minutes and needs Playwright:

```bash
node tools/swarm/check.js own                    # and layout, use, public, inside: what each one needs is in the file
python3 tools/swarm/real.py                      # seven real runs, watched headline by headline, in about eight minutes
```

CI runs the unit tests both ways on Python 3.10 to 3.13. On 3.10 three packaging tests skip because they need `tomllib` (Python 3.11+); a skipped FastAPI test fails the build.
