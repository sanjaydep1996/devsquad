# Changelog

All notable changes to DevSquad are documented in this file.
This project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.10.0] - 2026-12-27
The Swarm comes into DevSquad's window: 320 robots act out your own run while it happens.

### Added
- **Swarm, a new entry in the Studio's menu.** It takes the office's place. The menu, the buttons at the top and the chat stay where they are. You give DevSquad a task as always, and the robots build one shape for each step: a ball for the plan, a wall for the tests, a tower for the code, a wheel when a failed test is being repaired, an eye for the review, a hand for packing up, and a giant at the end.
- **Every shape stands for a step that DevSquad recorded**, and stays for at least four seconds. When a run is faster than the show, the show catches up, and it never leaves out a repair of the run on show. A run that isn't proven, or that stopped, is shown as just that, with the reason.
- **Click a robot** to read what each of the four agents said. **My runs** lists your runs, and each finished one lights a room of the building. A click on either shows the run again. At the end a button opens the Review Desk, where you decide as before.
- Runs from the command line and from `devsquad swarm next` show up too. **Full screen** shows the Swarm alone.
- Before your first run it plays the 80 recordings of the [public page](https://devsquad-swarm.sanjaydeep22ai.workers.dev), labelled "Example, not your runs".
- The page is part of DevSquad (about 4.5 MB) and loads nothing from the internet. Only the Studio itself may show it in a frame, and no other website can read your runs through it.
- `/api/v7/swarm/runs` and `/api/v7/swarm/runs/<id>`: your newest 100 runs, and one run as a story, on both servers.
- The public page's settings (`cloudflare/swarm`), the Blender scripts that made the robots, and the checks in a real browser (`tools/swarm`).

### Changed
- "Bug Swarm" is now called "Bug fixer", so that Swarm means one thing in the window.
- The office rests while the Swarm is open, and the other way round. Only one 3D scene is loaded at a time, because the AI model needs the computer more.
- The settings of the Studio's demo website include the Swarm, with the 80 recordings. The website still isn't online.

### Fixed
- **The chat lost a question and its answer** when you opened "AI Agents" and came back. Every agent now has a conversation of their own, and nothing in it is deleted.
- **The window comes back by itself** when DevSquad was stopped and started again. Before, the chat stayed disconnected until you reloaded the page. When it was started in another project, at the same address, the window loads itself again.
- **The Review Desk kept showing the change it had opened first**, so you could apply another one than you meant, and it didn't notice when a run ended. It now opens with the change you've just made, or the one the Swarm has just shown, loads it again each time and marks it in the list. Before anything is applied, it asks with your own words for the task.
- **A run that hadn't finished, or was cut off, could be "applied".** DevSquad said that it had worked, and no file changed. It's now refused, also with `--force`.
- **The chat said "Nothing ran. The office server isn't running"** when a run had failed, and when DevSquad was stopped in the middle of one. It now gives the run's own reason. When the connection broke, it says so, and where to look.
- **The chat said only "Done." for a run that wasn't proven**, also when its tests still failed. It now says "Not proven." with the reason. The relay window uses the same words, and it no longer calls a run failed when only the connection broke.
- The card beside the chat said "Model: Not connected" although DevSquad was there, and "Idle" while the agent was working.
- The Review Desk's button didn't count a run that had just finished.
- `/api/status` answered with an error under `devsquad up --fastapi`, so the window thought it wasn't connected. A task in the chat now says that this server takes none from there, and the Review Desk, which it doesn't have either, names the command that shows the change.
- Under `devsquad up --fastapi` any website could put the Studio in a frame of its own. Now none can, as with `devsquad up`.
- A task went to the terminal's agent instead of the chat's, after the terminal had been opened.
- A black block stood in the office's street when animations were off.
- A JavaScript project with a folder called `test` or `tests` got pytest, which found no tests. It now runs its own `npm test`, also when there's a script in Python in it, and a task without a named file then writes JavaScript.
- **Every task failed unless you had `qwen2.5-coder:7b`.** DevSquad now works with the models you have, a coding model first, and the bigger first. `DEVSQUAD_MODEL` or `--model` names one, and that is never swapped for another, and never used when it runs on Ollama's servers. When it isn't there, the error gives Ollama's own words and the command that downloads it.
- **Ollama was looked for only once, when DevSquad started.** It's now asked at the start of every run, so you can start it, or give it a model, later. The card, the chat, the setup check and a replay name the model that was really used. Older runs didn't record theirs, so a replay of one names none.
- **A test run without a single test counted as passed** with Node, Jest, Vitest, Mocha, Go and Cargo, and a project without a test script counted as "the test failed first". Both now say that nothing ran, and nothing is repaired. A run in which every test was skipped proves nothing either.
- **A run looked alive for five minutes after DevSquad was killed.** It's now shown as stopped as soon as DevSquad is back, and the next task plays without waiting.
- The chat's terminal took the codes of arrow keys, Home and Delete for text, "Clear" cleared a log that nobody saw, a button's result got mixed up with a second greeting under `--fastapi`, and in a narrower window the text was cut.
- When DevSquad was stopped while the office was still loading, the missing furniture, city and people stayed away until you reloaded the page.
- The Swarm said for a moment that DevSquad isn't answering when the whole browser had stood still.
- A silent run that a newer one had replaced could take the show back. It's now offered with "Show the other run".
- The four agents and the swarm hand over the same pages, and the eight stages at the bottom stay in their place.
- The relay window marked Apex as failed when nothing had run.
- A terminal code without its end made the rest of a message disappear.
- Both servers answer HEAD like GET. The standard one said 200 for every address, and the FastAPI one 405.
- The public page cut the owner's name beside an open list in windows 1100 to 1227 px wide, and on a small phone on its side a card of the tour covered the four robots.

### Known limits
- **Tried with a stand-in for the AI model**, which has its answers ready, and in Chromium on Linux without a graphics card. It was also opened in Chrome on a Mac, but no run has been watched there yet, and nobody has measured there how smooth it is or how much it slows a run down. A real AI model, Safari, Firefox and Windows haven't been tried.
- Without a graphics card the whole window is slow while the Swarm is open. In our tests, typing in the chat took about a second for each letter.
- It shows the runs on this computer. What teammates' computers are doing isn't shown.
- A run that begins and ends while another one is going on only lights its room, and when several end while one is being shown, only the newest is played after it.
- A run that is only slow says after five minutes that there's no news. So does a run that was cut off in an older version, on another computer, or on a disk that keeps no locks.
- A task in the chat always goes into `src/feature.py` or `src/feature.js`, because the chat has no way to name a file.
- On a phone the Swarm's place is small. Full screen shows everything.
- `devsquad up --fastapi` takes no tasks from the chat and has no Review Desk. The Swarm opens there, and shows runs from the command line and the task board.

## [0.9.1] - 2026-12-27
Loopholes in the swarm, found by running it on DevSquad's own code and by trying to break its rules. Each one has a test that failed before.

### Fixed: your work and your tests
- **A new card replaced the tests in its test file.** If that file already has tests, they stay as they are, and the new test goes into a file next to it. The same goes for every other run.
- **Work could be called proven because of files only you had**, and a commit you made during a run was pushed along. Every card is now built in a clean copy of the newest shared main branch. You can go on working meanwhile, on any branch, and your copy doesn't have to be up to date.
- **Only the card's own file and its test can be pushed.** Before, nothing checked that.

### Fixed: one card, one branch
- **Two computers could hand in the same card**, for example when a clock was wrong. The branch and the card now change in one step, all or nothing.
- **`done` freed the files of work that wasn't merged yet.** It now checks, also for squashed merges. `--force` is for work that isn't wanted.
- The Studio's Ship button pushed changes to files that someone in the swarm was working on.
- A link in the project gave a file a second name, so two cards could change it at once. A link or a folder can't be a card's file any more, and a card can't use one file as code and as its own test.

### Fixed: nothing blocks the board
- One damaged entry on the git server stopped everybody. It now stops only its own card, and `done` clears it.
- A card stayed taken for ever if a claim had no sensible time, if its computer never came back with a wrong clock (now `done --force`), or if nobody answered the question before the push (now it's free after `--minutes`, and a late yes still counts if nobody took it).
- A computer without an AI model, without the project's test program, or with tests that were broken before used up the three tries of every card.
- When a push arrived but its answer got lost, the same card was added twice.

### Fixed: test runs
- When the suite was already failing before a change, DevSquad blamed the change. It now says so.
- Tests that use git failed in the locked copy when git's settings came from the environment, or when you sign your commits.

### Added
- `DEVSQUAD_TEST_TIMEOUT`, in seconds, for projects whose tests take longer than two minutes.
- `devsquad swarm done --force`.

### Known limits
- Two branches that are each proven can still clash in meaning when both are merged. Your project's own checks have to catch that.
- Work from the Studio's Ship button doesn't hold its files until it's merged. Only cards of the swarm do.

## [0.9.0] - 2026-12-26
Two big changes: tests written by the AI are locked in, and several DevSquads can work on one project.

**Before you update:** tests that use the internet, or write outside the project, are now refused when DevSquad runs them. If your project needs that, see `DEVSQUAD_TEST_NETWORK` and `DEVSQUAD_TEST_WRITES` below. Windows has no lock yet.

The lock closes two gaps found by recording 0.8.1 from the outside. The teamwork is a first version: tried with copies of a project on one computer, not yet on GitHub.

### Fixed
- **A generated test could change files outside the copy.** It can now write only in the copy, and so can every program it starts. The operating system holds the lock: Landlock on Linux 5.13 or newer, Seatbelt on macOS.
- **A generated test could open connections, and push code.** It now reaches nobody. Where the computer allows it, tests can still talk to a server they started themselves.
- A test run that leaves a program behind doesn't keep it running any more.

### Added
- **`devsquad swarm`: a shared board, and one card for each DevSquad.** `add` puts a card on the board, `next` takes a free one, runs the agents and pushes proven work as its own branch, `status` shows who has what, and `done` frees the files after the merge.
- **No two DevSquads work on the same card or the same file.** Taking a card also takes the file it names and its test, all or nothing, on the project's own git server. No other server or account is needed.
- A card is free again when a computer goes silent for 30 minutes (`--minutes`). After three tries that weren't proven it waits for a person.
- A task board card can name the file it changes (`file`, `test_file`), and the run then changes that file.
- **Skills for Claude, installable as a plugin** (`swarm-skills/`). The first one, `split-into-cards`, turns a big request into cards that several DevSquads can build at the same time. A script refuses plans that would collide, and adds one wave at a time.
- `devsquad swarm status --json`, for programs.
- The log of a run says how its tests were locked in, or that this computer can't do it (Windows). It also says when a failure may come from the lock.
- `DEVSQUAD_TEST_WRITES=/a/folder` and `DEVSQUAD_TEST_NETWORK=1`, for projects whose tests need more.

### Changed
- The README opens with DevSquad Swarm: pictures, the recorded test results and a [live demo](https://devsquad-swarm.sanjaydeep22ai.workers.dev). Two links to demo pages that weren't online are gone.
- Two Studios on one project can't run the same card any more. Once `devsquad swarm` was used in a copy, its Studio also refuses files that others have taken.

### Known limits
- A locked test can still read your files, and change the permissions of files you own. On Linux it can talk to programs that listen on a socket file you may use, such as Docker's. On a Mac it can connect to programs on the same computer.
- On Ubuntu and in containers, the network can often only be closed completely. Tests that start their own server then need `DEVSQUAD_TEST_NETWORK=1`.

## [0.8.1] - 2026-12-24
Two gaps in the throwaway copy, found by running DevSquad against deliberately bad generated tests.

### Fixed
- **A generated test could change your real installed packages, and the change was still called proven.** `node_modules`, `venv`, `.venv`, `env` and `vendor` were links to the real folders. They are copied now, with the system's `cp` (0.4 s for a 261 MB virtual environment, instant on disks that can clone files). Without enough disk space they are linked as before. Either way, if a real package changes during a run, the change is unproven and the files are named.
- **Passwords in `.env` could reach the model and the saved task.** When a generated test printed the file and failed, its output went into the next prompt and `.devsquad/`. The copy now has placeholders for secret values, and real values are blanked out of captured test output, including the Studio terminal and the MCP test tool.

### Added
- `DEVSQUAD_REAL_ENV=1` gives the copy the real `.env` files, for projects whose tests need them. Their secrets are still blanked out of the output. The run's log says when values were replaced.

## [0.8.0] - 2026-12-22
The 3D office and the city outside it, built in Blender, and a round of trust fixes: undo that really undoes, no made-up numbers, and failures that say so.

### Fixed: your work and your files
- **Rollback left files behind and could overwrite your edits.** It now deletes the files the change created, restores the original even when several changes touched one file, and refuses, changing nothing, if you've edited one of its files since. Rolling back a task that isn't applied is an error, not a "✓".
- **Apply overwrote edits made after the run started.** It now refuses and names the files, with or without `--force`.
- **One damaged task file broke the Review Desk and `devsquad review`.** It's skipped and named. Task files are written whole or not at all, carry a schema version, and ignore fields from newer versions.
- **A run whose model failed stayed "staged" with nothing in it.** It's marked `failed`, with the reason, and can't be applied.

### Fixed: honesty
- **One "Run a relay" click ran the whole relay six times.** It's one run now. The dialog follows the four agents that do the work, starts empty, and no longer offers a stack choice that was ignored.
- The Studio shows cost, token and cache numbers only from your own `data/usage.json`, and "No usage data" without one. The invented fallback numbers, the "AI health" score and a replay made up from usage totals are gone. Example numbers show only if you allow them in Settings, labelled.
- The Safety Fence switch, which wasn't connected to anything, is gone. The working one is Tools → Command guard.
- The fallback hint told people to `pip install 'devsquad[server]'`, which is someone else's package on PyPI.
- README claims corrected: `.gitignore`, isolation, rollback, "100% local", blast radius, and the dead demo link.

### Fixed: safety
- **The command guard let pushes, publishing and deploys through.** It now blocks every `git push`, `git remote add` and `set-url`, `mvn deploy`, `gradle publish`, `cargo`/`poetry`/`uv publish`, `docker push`, `gh release create`, `kubectl`, `helm` and `terraform` changes, `xargs rm`, and `curl ... | python`, also inside `uv run`, `poetry run`, `npx` and `xargs`. Ship still pushes after you confirm. If your test command needs one of these, allow that exact command.
- Tests no longer see your SSH agent, or AWS, Azure, Google Cloud, Kubernetes and Docker logins.

### Fixed: command line and server
- `devsquad --version`, `python -m devsquad`, errors on stderr, a clear message when the port is busy, and an empty goal is refused.
- **`devsquad task` exits 0 only when the change is proven**, and 1 otherwise. It used to exit 0 always.
- A request body that isn't a JSON object, or a text field of the wrong type, is a 400 instead of a dropped connection.
- Runs in one project take turns instead of all copying it at once.
- Ollama gets a context window big enough for the prompt and the answer, and local models get 300 seconds per answer instead of 60 (`DEVSQUAD_MODEL_TIMEOUT` changes it).

### Added
- `tools/blender/build_office_city.py` builds the office's look in Blender: `models/office/furniture.glb` (desk with monitor, keyboard and drawer unit; task chair; snake plant; fiddle-leaf fig; three-seat and two-seat sofas; coffee table; meeting table; floor lamp), seamless oak and carpet textures, three modelled-and-baked tower facades, and `models/city/city.glb` (the tall tower and a rooftop kit). Ambient occlusion is baked into the furniture's vertex colours. The output is deterministic.
- The page swaps each box piece for its model in place, lays the facades out in metres on every tower, puts the rooftop kit on each roof, and gives the glass reflections of its own sky by day and lit rooms at night.
- Both servers serve `/models/office/` and `/models/city/`, only `.glb` and `.webp` files with lowercase names, as `model/gltf-binary` and `image/webp`.
- The tallest tower is modelled after the Burj Khalifa's public plans and photos: a Y of three wings round a hexagonal core, 27 setbacks climbing in a spiral to 585 m, its own baked skin (silver glass between vertical steel fins, evenly lit at night), pinnacles and a spire to 828 m.
- `tests/test_office_look.py`: the models fit where the boxes stood (desk height, seat height, sofa and table sizes, the live screen in front of the monitor glass), the tower's Y plan and spiral setbacks, the files exist at their sizes, the page falls back, and the servers send only these files.

### Fixed
- **The camera could go inside the reef tank** (and through the rack, furniture, walls and people) by scrolling or walking into it. It now stays out of every solid thing and leaves one the way it came in; glass walls and the glass roof stay see-through.
- **Fish could swim through stones, corals, the glass and each other.** Each fish keeps a box round its whole body (nose to tail tip, fin to fin, at any heading and tilt) inside the water and clear of everything; tangs swim above what stands below them. Checked over 5 simulated minutes: no overlap.
- Stones in the tank were flattened before they were turned, so some stood taller than intended and corals floated beside them. They now stand at their set height, and the corals and anemone sit on them.

### Changed
- Phones, devices with 2 GB of memory or less, `?blender=off` and any page where a file doesn't load keep the built-in look. Clickable pieces that are replaced (the meeting table) keep their hit area.
- README screenshots of the office, by night and by day.

## [0.7.1] - 2026-12-17
Honest results: a check that ran nothing never reports a pass, and a failure never rolls up into one. What works today, what's partial and what's a simulation is in [docs/STATUS.md](docs/STATUS.md).

### Fixed
- **The Studio terminal printed made-up results.** The FastAPI WebSocket answered any input containing "test" with "100% PASS - 14 tests", and the page's preset buttons always showed a passing suite, a clean `git status`, "0 breaking changes" and "100/100 SECURE". The terminal now runs a short list of real commands on the project (`test` through the command guard, `git status`, `blast`, `audit`) through one module, `devsquad/core/terminal.py`, used by both servers over HTTP (`POST /api/terminal`) and the WebSocket. Anything else is refused.
- **The Bug Swarm staged a stub that replaced the target file** (`def handle_issue(): return True`) with an `assertTrue(True)` "reproduction", then marked it `verified` after running the old tests. It now runs the relay's proven-TDD flow with the bug report as reference.
- **The MCP desk hub's four tools returned fixed answers** (17 tests passed, risk LOW, no flakiness, score 100). They now run the tests, the blast-radius analysis, the flaky test chamber and the security scan for real.
- **A run where no tests ran could count as green** (Python 3.10 and 3.11 exit 0 on "Ran 0 tests"). Such a run is now `unproven`, in the relay and in `devsquad fix`.
- **A missing test runner counted as a failing test.** A project with a `tests/` folder gets `pytest -v`, and where pytest isn't installed, "No such file or directory: 'pytest'" was read as the red half of a proven change. It's now "not run" (exit 127): the change is `unproven`, the relay doesn't try to heal it, and the status board lists it as a blocker with the reason.
- **Applying a still-failing change needed no confirmation.** `apply` now refuses `tested_red` as well as `unproven` changes unless forced, and records what an applied change was proven by.
- `/api/spawn` reported `tests_passed: true` when no tests ran and always said "and test verification". It now reports `proven` and the run's verdict. The Review Desk badge says PROVEN, FAILING, UNPROVEN or NOT TESTED instead of PASS for any passing suite.
- The security scan reported SECURE 100/100 after scanning 0 files and called itself a pentest. With nothing to read it says `NOT_SCANNED`; otherwise it says it is a pattern scan.
- The accessibility check scored a blank page 100 when there was no `index.html` and claimed WCAG 2.1 AA compliance. It now says nothing was checked, and names its four checks.
- Blast radius defaulted to DevSquad's own `devsquad/server/server.py` and answered LOW for files that don't exist. It now uses the files changed in git and answers `UNKNOWN` when nothing could be analyzed.
- Chaos Lab marked every drill `verified_by_qa` and `HEALED`, with a random recovery time. It is labelled a simulation: unverified, real elapsed time, status `PATCH_PROPOSED`.
- The merge arena invented reasons for each agent's change, said "Ready to commit!" after a syntax check, and silently dropped one side. Its import step also undid the function version it said it kept. It now reports facts, names the dropped side (`NEEDS_REVIEW`), and the merged code matches what it reports.
- The model router listed two models that weren't installed and reported a `cloud_fallback` DevSquad never uses. It lists only models it finds and suggests one to pull.
- Studio panels no longer show a perfect result when the server can't be reached (security, accessibility, merge, chaos, local models); they say nothing was run.

### Changed
- CI also runs the tests with FastAPI installed, and fails if a FastAPI test is skipped. Before, those tests were always skipped in CI.
- README claims corrected to match the code; see docs/STATUS.md.

## [0.7.0] - 2026-12-03
### Added
- **Standups** (`devsquad/core/speech_standup.py`, `devsquad standup`, Workshop → Standup): each agent's 30-second script from recent commits, the task board and test runs, read aloud with the browser's voices.
- **Test data** (`devsquad/core/synthetic_data.py`, `devsquad testdata`, Workshop → Test data): seed rows from SQL `CREATE TABLE` statements or Pydantic / dataclass models, with UAE names, mobiles, Emirates IDs and IBANs that pass their checksums but belong to no one. Same seed, same data. Optional edge-case rows and fuzz cases; JSON and SQL saved to `.devsquad/synthetic/`.
- **Licence check and SBOM** (`devsquad/core/dependency_guard.py`, `devsquad deps [--sbom FILE]`, Quality → Licences & SBOM): each direct dependency's licence family checked against the project's; strong copyleft in a permissive project is a conflict and `devsquad deps` exits 1. CycloneDX 1.5 SBOM to download or save.
- **UAE data guard** (`devsquad/core/uae_data_guard.py`, `devsquad uae-scan`, Quality → UAE data guard): checksum-verified Emirates IDs and UAE IBANs, UAE mobiles and TRNs in the code, masked; ones written to a log or printed are high. Every relay run now checks what its change would add, shown on the Review Desk and in `devsquad review`.
- **Alerts** (`devsquad/core/notifications.py`, Workshop → Alerts): Slack, Discord, Telegram or desktop notifications when a run is staged for review, a run's tests fail, or a change is applied. Webhooks stay on this computer, shown masked, and the file that holds them is added to `.devsquad/.gitignore` so it can't be committed by accident.
- `/api/v7/` routes on both the built-in server and the FastAPI server.

### Fixed
- Undefined `meta_total` in the file tree when a repo had more files than the limit.
- `apply` checked paths with a string prefix, so a sibling folder such as `/repo_evil` passed as `/repo`; it also refuses `.git` and symlinks that point outside now.
- Generated test code no longer sees environment variables named like keys, secrets, tokens or passwords.
- Bisect and the flaky test chamber no longer write `.pyc` files, which made two bisect tests fail on macOS.
- The local-only check refuses a request with no Host header.
- The built-in server sends a Content-Security-Policy, nosniff, `X-Frame-Options: DENY` and no-referrer; a bad Content-Length is a 400 and a JSON body over 2 MB a 413.
- The FastAPI app and the MCP hub report the real version instead of 0.5.1, 0.2.0 and 0.3.0.

## [0.6.0] - 2026-11-15
### Added
- **Proven TDD** (`devsquad/core/sandbox.py`, `devsquad/runtime/relay.py`): the test is written first and must fail against today's code before any code is written; a test that passes too early is rewritten once. Red and green evidence is saved with the run and shown on the Review Desk. A change whose test never failed has the new status `unproven` and is refused by `apply` unless forced.
- **Sandbox runs**: tests now run in a throwaway copy of the project with the staged files written in. Before 0.6 the relay ran the tests against the untouched project, so a green result did not test the new code.
- **Command guard** (`devsquad/core/command_guard.py`): risky commands are refused and logged before they run, in the test runner, the flaky test chamber and git bisect. Allow exact commands in Tools → Command guard or with `devsquad guard allow`.
- **Fresh-eyes reviewer** (`devsquad/core/fresh_review.py`): a second review that sees only the goal and the diff. Gamma's pattern review now also runs on every relay run.
- **Fix my failing test** (`devsquad/core/fixer.py`, `devsquad fix`, `POST /api/v6/fix`): finds the code file a failure points at and fixes the code, never the tests.
- **Multi-repo workspace** (`devsquad/core/workspace.py`, `devsquad workspace`): one goal across several repos, reviewed and applied as one change, only when every repo is green.
- **Contract drift guard** (`devsquad/core/contracts.py`, `devsquad contracts`, `GET /api/v6/contracts`): frontend API calls checked against backend endpoints from OpenAPI, FastAPI, Flask, Django, Express and Spring; staged backend changes that remove an endpoint the frontend calls are flagged.
- Studio: Workshop tabs Workspace, Fix tests and Command guard; Review Desk panels for proven TDD, the fresh-eyes review, the pattern review and contract drift.
- `DEVSQUAD_OLLAMA_URL` and `DEVSQUAD_VLLM_URL` settings.

### Fixed
- The test suite no longer talks to a real local Ollama, so it gives the same results on every machine (two tests failed on machines with Ollama installed).
- The server no longer prints a traceback when the browser drops a connection (0.5.2 fix, included here).

## [0.5.1] - 2026-11-14

### Fixed
- `pip install -e .` and `pip install .` failed with "Multiple top-level packages discovered in a flat-layout: ['data', 'devsquad']". Only the `devsquad` package is packaged now, with its web page, people models and field guides.
- The licence uses the current SPDX form (`license = "MIT"`), which removes the setuptools deprecation warning.

## [0.5.0] - 2026-11-13

### Added
- **Workshop** panel in the studio with five tabs: Task board, Plan then build, New app, DevOps desk and Setup.
- **Task board** (`devsquad/core/taskboard.py`): cards as Markdown files in `.devsquad/tasks/`, four columns, Assign to squad, and read-only GitHub Issues import through `gh`.
- **Plan, then build** (`devsquad/core/planner.py`): editable plans with owners, risks and questions; approval adds cards to the board.
- **Greenfield bootstrapper** (`devsquad/core/bootstrapper.py`): one sentence becomes a FastAPI + SQLite app with login, a web page, tests, README and ADR, staged and copied only into an empty folder.
- **DevOps desk** (`devsquad/core/devops_desk.py`): Dockerfile, compose, CI, Cloud Run, Kubernetes and `.env.example` drafted from what the project actually uses.
- **First-run setup** (`devsquad/core/setup_check.py`): checks for Ollama, models, git and pytest, with model downloads.
- **PDF and image reading** (`devsquad/core/doc_reader.py`): PDF text extraction with the standard library; image descriptions from a local vision model.
- `/api/v5/` routes shared by the standard and FastAPI servers (`devsquad/server/v5_api.py`), behind the same local-only guard.

- **Walk into the 3D office**: view presets (Overview, Desks, Meeting room, Lounge, Window, Walk in), turn and zoom buttons, zoom toward the pointer, right-drag to move, double-click to go to a spot or see a person's face, and keyboard controls (W A S D, Q E, + -, 1-6, R), with a help card.
- **Session Replay of relay runs**: `/api/replay` replays a run step by step from the flight recorder, or from its log for older runs. Replay returned 404 before.
- **Realistic, rigged people** in the 3D office: eight Microsoft Rocketbox avatars (MIT, notice in `devsquad/web/models/people/`) converted to glTF, with recorded walk, sit, typing, talk, listen, present, coffee and phone motion. You can pick your look in Settings. The drawn people remain the fallback.
- **Task board on the office wall**: the Workshop board drawn as sticky notes; a card moving to In progress sends its owner to the board and back to their desk. New **Board** view (key 7).
- **Desk card**: click a desk or a person for their card, next card, last run, ETA and blockers (`POST /api/v5/desk/<id>`).
- **Know-how: field guides** (`devsquad/knowledge/*.md`, `devsquad/core/knowledge.py`): fundamentals and decision rules in eight fields, Research included. Agents look up what fits each task, decide from it and name the guide: in the run log, `decisions.md`, plans and desk cards. Projects can add their own in `.devsquad/knowledge/`. New Workshop tab and `/api/v5/knowledge` routes.
- **Research desk** (`devsquad/core/research.py`): a research question becomes a runnable study (method, sample, script, synthesis), exportable as Markdown or PDF.
- **Lessons from reviews** (`devsquad/core/lessons.py`): Teach the team in the Review Desk writes your reason as a field-guide rule the agents use next time.
- **Ship from the Review Desk** (`devsquad/core/shipping.py`): preview, then commit in a separate worktree, push and open a PR with `gh`, only after you confirm.
- **Code review agent** (`devsquad/core/code_review.py`): Gamma reviews added lines in uncommitted changes, a branch, a PR or a staged run, against the field guides.
- **Guided first-run tour**, also under Tools.
- **Reef tank** in the 3D office, beside the server rack: two clownfish at their anemone and two blue tangs.
- **Your own people**: a model in `.devsquad/people/` (kept out of git) replaces the shipped one with the same name.
- **Export as Markdown or PDF**: plans, run replays and post-mortems (`GET /api/v5/export/<plan|replay|postmortem>/<id>.<md|pdf>`), with a standard-library PDF writer (`devsquad/core/export.py`).

### Changed
- **More realistic people**: one smooth head shape with eyes that blink, eyelids, brows, nose, ears and mouth; hair that follows a real hairline; shaped torso, hands and shoes; fabric and skin materials; weight shifts and a hip sway when walking.
- **People don't walk through or circle each other**: walkers keep to their right and slow down behind someone going the same way. Name tags no longer pile up.
- **You walk the floor**: checking in at desks, watching whoever is on a real task, coffee, whiteboard, window and sofa, and leading meetings from the head of the table.
- **DEVSQUAD sign** is now light letters on a dark panel, readable by day and by night.
- **Panels**: content is never squashed (the Roadmap's Mermaid graph was cut to one line); Review Desk, Settings and Visual QA fit on phones; Escape closes every panel.
- **Tidier topbar**: the everyday actions stay in view and 16 other tools are grouped under Build, Quality and Tools menus (keyboard friendly). At 1280 to 1440 px the topbar is two rows instead of four or five, and on phones it is one row that scrolls sideways, so the office gets the space.
- **README screenshots** now show the current 3D office (night and day) and the Workshop board.
- **Flight Recorder shows real runs only**: pick a run, scrub its recorded steps and write its post-mortem from the record. The sample timeline and the made-up post-mortem are gone.
- **Flaky tests are real**: the runner now runs your test command repeatedly with a different hash seed per run and reports actual results. The old simulation is kept only as a deprecated function that says it ran nothing.

## [0.1.0] - 2026-11-09

### Added
- **Core Staging & Unified Diff Engine** (`devsquad/core/`):
  - In-repo context scanner detecting languages, project files, and test runners (`pytest`, `npm test`, `cargo test`, `go test`).
  - Unified diff generation with atomic patch application and one-click rollback from `.devsquad.bak`.
  - Staging Deck managing quarantined task manifests in `.devsquad/staging/`.
- **Specialized Multi-Agent Swarm** (`devsquad/agents/`):
  - **Apex**: Lead Architect generating contract specifications (`spec.md`).
  - **Alpha**: Senior Engineer implementing clean, modular code.
  - **Gamma**: QA Specialist generating tests and running the test runner in a subprocess.
  - **Delta**: DevOps Specialist preparing git branches and conventional commits.
- **Closed-Loop Auto-Healing Relay** (`devsquad/runtime/`):
  - Autonomous pipeline relaying tasks from Spec ➔ Code ➔ Test ➔ Git Branch.
  - Automated test diagnosis: on failure, test tracebacks loop back to Alpha for up to 3 self-healing iterations until tests are green.
- **Local-First Model Layer** (`devsquad/llm/`):
  - Zero-dependency stdlib networking for Ollama (local default), OpenAI-compatible, Anthropic, and Template fallbacks.
- **DevSquad Studio & Review Desk** (`devsquad/server/`, `devsquad/web/`):
  - Zero-dependency local web server on port 8080 with Server-Sent Events (SSE).
  - Retro-modern virtual office canvas showing Apex, Alpha, Gamma, and Delta working in real-time.
  - The Review Desk: visual split diff viewer, test runner output logs, and 1-click apply/rollback.
- **CLI Commands** (`devsquad/cli.py`):
  - `devsquad init`: Scans repository and creates `.devsquad/config.json`.
  - `devsquad task "<goal>"`: Dispatches full autonomous relay in the terminal.
  - `devsquad up`: Launches the interactive Studio web workspace.
  - `devsquad review [task_id]`: Terminal diff inspector.
  - `devsquad apply <task_id>`: Applies verified diffs to codebase.
  - `devsquad rollback <task_id>`: Restores working tree.
