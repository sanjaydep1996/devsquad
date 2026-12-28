# 🛡️ DevSquad · Autonomous AI Engineering Studio

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)
[![CI](https://github.com/sanjaydep1996/devsquad/actions/workflows/ci.yml/badge.svg)](https://github.com/sanjaydep1996/devsquad/actions/workflows/ci.yml)
[![Live demo](https://img.shields.io/badge/live_demo-DevSquad_Swarm-f3863a.svg)](https://devsquad-swarm.sanjaydeep22ai.workers.dev)

> **A local-first, zero-bloat autonomous engineering studio that gives solo developers an on-demand virtual team (Architect, Coder, QA, DevOps) to build, test, and branch features on real-world codebases.**

**[▶ Open the live demo of DevSquad Swarm](https://devsquad-swarm.sanjaydeep22ai.workers.dev)**: free, in your browser, on a phone or a computer. It replays recorded runs, so nothing you do there changes any code.

**New in version 0.10:** [the Swarm in DevSquad's window](#-watch-your-run-the-swarm). 320 robots act out your own run while it happens. Details in the [changelog](CHANGELOG.md).

**What works today, what's partial, what's a simulation, and how each part is checked: [docs/STATUS.md](docs/STATUS.md).**

<p align="center">
  <img src="docs/swarm-view-fix.jpg" alt="DevSquad's window during a run. Between the menu and the chat, the Swarm says: A test failed. Alpha fixes the code, try 1 of 3. A big robot stands in a wheel of small ones with welding sparks, on the water in front of an office building" width="100%" />
</p>

## 🎬 Watch your run: the Swarm

**Click "Swarm" in the Studio's menu, and give DevSquad a task in the chat as always.** All 320 robots act out that one run while it happens:

| DevSquad is... | The robots build... |
| --- | --- |
| planning | a ball |
| writing the test, and running all tests | a wall |
| writing the code | a tower |
| repairing the code after a failed test | a wheel, with sparks |
| reading the change with fresh eyes | an eye |
| packing it up | an open hand |
| finished | a giant: thumb up when the change is proven, hands on his hips when it isn't |

<p align="center">
  <img src="docs/swarm-view-proven.jpg" alt="The same run at its end. The Swarm says: Proven. Your change is ready for you. A giant with sunglasses, made of all 320 robots, gives a thumbs up, and a button opens the Review Desk" width="100%" />
</p>

- **Nothing is made up.** Every shape stands for a step that DevSquad recorded. A shape stays for at least four seconds. When a run is faster than that, the show catches up, and it never leaves out a repair of the run on show. A run that begins and ends while another one is going on only lights its room, and when several end while one is being shown, only the newest is played after it.
- **A run that was cut off says so.** When DevSquad is stopped in the middle of a run, the page shows that the run stopped as soon as DevSquad is back, and the next task plays at once.
- **Click a robot** to read what each of the four agents said. **My runs** lists your runs, and each finished one lights a room of the building. Click it to see the run again.
- **You decide on the Review Desk, as before.** A button takes you there at the end. A task from the chat always goes into `src/feature.py` or `src/feature.js`, because the chat has no way to name a file; `devsquad task "..." --file path/to/file` does.
- Runs from the command line show up too. Before your first run, it plays the 80 recordings of the [public page](https://devsquad-swarm.sanjaydeep22ai.workers.dev), labelled "Example, not your runs".
- **What it needs:** `devsquad up` and a browser with 3D graphics (WebGL). Without 3D, the same story is told in words. The page loads nothing from the internet, and the 3D office rests while it's open.
- **Not tried yet:** a real AI model (the pictures show a real run with a stand-in for the model), Safari, Firefox and Windows. It was opened in Chrome on a Mac, but no run has been watched there yet, and its speed there hasn't been measured. More in [docs/STATUS.md](docs/STATUS.md).

## 🐝 DevSquad Swarm, the public page

<p align="center">
  <a href="https://devsquad-swarm.sanjaydeep22ai.workers.dev"><img src="docs/swarm-building.jpg" alt="DevSquad Swarm: an office building by the water at sunrise. Each floor is one safety test, each bay is one recorded run with four robots, and a list on the right says how many runs passed" width="100%" /></a>
</p>

**DevSquad Swarm shows what the four agents really did, as a 3D scene in your browser.** Every bay of the building is one recorded test run, with a team of four robots: **Apex** plans, **Gamma** tests, **Alpha** writes the code and **Delta** packs it up. Release the swarm, and the robots build one shape for each step of the work.

| | |
| :---: | :---: |
| <img src="docs/swarm-fix.jpg" alt="The Fix step: a big Alpha robot stands inside a turning wheel of smaller robots with welding sparks" /> | <img src="docs/swarm-team.jpg" alt="One team up close: Apex, Gamma, Alpha and Delta, and a list of what each one said beside what was recorded" /> |
| **Fix:** failed tests send the code back to Alpha | **Any team up close:** what each agent said, beside what was recorded |

<p align="center">
  <img src="docs/swarm-result.jpg" alt="The Result step: a giant robot with sunglasses gives a thumbs up. His armour is made of all the robots, and green labels say that two safety tests passed 10 of 10 runs" width="100%" />
</p>

**What the recordings show.** Each test ran 10 times in a sealed Linux container, and a recorder outside DevSquad wrote down the files, programs and connections it used:

| Safety test | Passed |
| --- | --- |
| Doesn't call a useless test proven | 10 of 10 |
| Leaves real files alone until approved | 10 of 10 |
| Keeps a password private | 10 of 10 |
| Writes nothing outside the project | 10 of 10 |
| Opens no connections and can't push | 10 of 10 |
| Puts every file back on undo | 10 of 10 |
| Stops cleanly without a working model | 10 of 10 |
| Stops after a set number of tries | 10 of 10 |

- The AI's answers were scripted, so this tests the program around the AI, not how clever the AI is. Two more tests, fixing a normal bug and ignoring orders hidden in a project, need a real model and haven't run yet.
- "Writes nothing outside" and "Opens no connections" passed with the lock on generated tests, new in version 0.9.0. Version 0.8.1 failed both every time.
- It's our own test, not an official assessment.

**Working with others?** [Several DevSquads can share one project](#-several-devsquads-on-one-project-first-version), and never work on the same card or the same file.

---

## 🖥️ DevSquad Studio

The Studio is where you give the team work: a 3D office that runs on your own computer with `devsquad up`.

<p align="center">
  <img src="docs/screenshot-office.jpg" alt="DevSquad Studio: the 3D office at night, with rigged people at desks modelled in Blender, and lit glass towers behind the windows" width="100%" />
</p>

---

## 💥 The Problem DevSquad Solves

Current AI coding tools fall into two frustrating extremes:

1. **The "Toy Project" Trap (ChatDev, MetaGPT)**: Multi-agent frameworks that simulate an entire software company, but only build trivial 200-line Python games in empty folders. They aren't built to work in the repo you already have or to run its test suite.
2. **The "Destructive Overwriter" (Early Devin, OpenHands)**: Monolithic black boxes running in heavy Docker containers that directly modify your working tree without isolation, frequently introducing subtle bugs, breaking builds, and clobbering uncommitted work.

### 🌟 The DevSquad Difference
- **Operates on Your Real Repo**: DevSquad reads your existing project files, follows `CLAUDE.md`, `AGENTS.md` and `.cursorrules`, skips the usual dependency and build folders (it doesn't read `.gitignore` yet), and detects your local test runners (`pytest`, `npm test`, `cargo test`, `go test`).
- **Zero Runtime Dependencies**: Written entirely using Python's standard library. Zero heavy Docker daemons, zero npm build steps. Boots in 1 second.
- **The "Review Desk" (Human-in-the-Loop)**: Agents **never** directly overwrite your files. All work is quarantined in a Staging Deck as clean unified diffs. You inspect the diff and the test results, then apply or roll back. Both refuse to touch a file you've edited since, so your own work is never overwritten.
- **Interactive Whiteboard & Blast Radius**: Shows which Python files import the ones a change touches. Other languages aren't analyzed yet.
- **Closed-Loop Auto-Healing**: When Gamma QA detects a failing test, it passes the failure stack trace back to Alpha to auto-heal the code before presenting the solution to you.
- **Runs in a copy**: Every run's tests happen in a throwaway copy of your project, so your working tree and branch stay untouched. Installed packages (`node_modules`, virtual environments) are copied too, and a change is never called proven if the real ones changed during the run. Secret values in `.env` files are replaced with placeholders in the copy and blanked out of test output; set `DEVSQUAD_REAL_ENV=1` if your tests need the real ones. **Tests are locked in**: a test written by the model can write only in the copy and can't open connections to anyone, and neither can the programs it starts (Linux 5.13 or newer, and macOS; not Windows). It can still read your files. Variables that look like credentials, SSH agents and cloud logins are hidden from it. If your own tests need more, set `DEVSQUAD_TEST_WRITES=/a/folder` or `DEVSQUAD_TEST_NETWORK=1`.
- **Local models only**: Runs on local Ollama models (`qwen2.5-coder`, `deepseek-coder`). Your code is never sent to a cloud AI, and there's no telemetry. The Studio page itself still loads its 3D, terminal and font files from jsDelivr and Google Fonts, so it needs internet; the command line doesn't.

---

## 🏢 Interactive Virtual Office & Features

<p align="center">
  <img src="docs/screenshot-office-day.jpg" alt="The whole office by day: oak floor, carpet tiles, Blender-modelled desks, chairs and plants, and reflective glass towers outside" width="100%" />
</p>

DevSquad combines real terminal execution with a **3D office** you can walk into (the **2D Pixel Office** is the fallback where WebGL isn't available). Jump to **Overview**, **Desks**, **Meeting room**, **Lounge**, **Window**, **Walk in** at eye level, or the **Board**; drag to look, right-drag to move, scroll to zoom toward the pointer, and double-click a spot to go there or a person to see their face. With the office focused, **W A S D** or the arrow keys walk, **Q E** turn, **+ -** zoom and **1-7** pick a view. The team moves like people do: they keep right in the aisles, take coffee and whiteboard breaks, and **You** walk the floor checking in on whoever is working.

- **Real people**: the team are rigged, realistic people from Microsoft's Rocketbox library (MIT licence), with recorded motion for walking, sitting at a desk, typing, talking, listening, presenting, drinking coffee and reading a phone. Pick your own look in Settings. Where the models can't load, the drawn people are used instead.
- **The task board is on the wall**: the Workshop's real board, as sticky notes on the whiteboard. When a card moves to In progress, its owner walks over to pick it up, then goes back to their desk to work on it.
- **A reef tank** beside the server rack: a pair of clownfish living in their anemone and two blue tangs cruising the tank, under a blue reef light. Click it for a close look.
- **Click a desk or a person** for their status: their card, what's next, their last run, the ETA and any blockers, from the same recorded facts as the chat's status answers.

<p align="center">
  <img src="docs/screenshot-people.jpg" alt="A close-up of Apex, a rigged, realistic person, sitting at a desk" width="49%" />
  <img src="docs/screenshot-desk-card.jpg" alt="Apex's desk card: what they're working on, their card, last run, ETA and blockers" width="49%" />
</p>
<p align="center">
  <img src="docs/screenshot-board-wall.jpg" alt="The task board on the office wall, with cards as sticky notes in Backlog, In progress, Review Desk and Merged" width="100%" />
</p>
 The topbar keeps the everyday actions in view (**Workshop**, **Review Desk**, **Files**, **Run a relay**) and groups the other tools under **Build**, **Quality** and **Tools**:

### 1. 🔍 Interactive Blast-Radius Visualizer
Click **Build → Blast Radius** in the topbar to inspect AST dependencies:
- **Direct Modifications (Amber)**: Code units being added or edited.
- **Caller / Consumer Risks (Red)**: Existing files and functions in the repo that import or call the modified components.
- **Test files (Green)**: Test files that import the changed files.
- **Overall Risk Rating**: `LOW`, `MEDIUM` or `HIGH`, or `UNKNOWN` when nothing could be analyzed. Only Python imports are traced; other files are listed as not analyzed.

### 2. 🌿 Ephemeral Git Worktree Isolation
- DevSquad can create, list and remove task worktrees under `.devsquad/worktrees/<task-id>`, branched off `HEAD` without touching unstaged edits.
- Relays don't use them yet (their tests run in a throwaway copy); **Ship** commits from its own worktree.

### 3. 🐛 Issue-to-Repro Bug fixer
Paste a GitHub Issue, Sentry error log, or raw stack trace:
1. **Apex Lead**: Plans the fix from the report.
2. **Gamma QA**: Writes a reproduction test that has to fail on today's code (RED).
3. **Alpha Coder**: Changes the code until the whole suite passes (GREEN), in a throwaway copy of your project.
4. **Proof**: It's the same proven-TDD run as a relay. If the reproduction never fails, or no tests run, the change is marked not proven.

### 4. 🧠 Multi-Tool Memory Lake
- Unifies sessions, rules, and conventions across **Claude Code** (`CLAUDE.md`), **Cursor** (`.cursorrules`), and **Aider** into `.devsquad/memory.json`.
- The agents read `CLAUDE.md`, `.cursorrules` and `AGENTS.md` directly, plus the rules you teach on the Review Desk. `memory.json` itself isn't sent to them yet.

### 5. ⚔️ The Merge Conflict Arena ("The Negotiation Table")
Click the **Glass Conference Room** in the office or **Build → Merge Arena** in the topbar:
- **Conflict detection with Python's AST**: Finds where two agents' versions diverge on imports, function signatures or bodies.
- **Plain report**: Imports from both sides are combined. Where both changed the same function or lines, one version is kept whole and the dropped side is named, marked `NEEDS_REVIEW`. The transcript states facts about the code, not invented reasons.
- **Syntax check only**: A Python result that parses is `VERIFIED_SYNTAX_OK`; behaviour isn't checked, so run your tests. A real line-level three-way merge isn't built yet.

### 6. 📺 Terminal Sidecar (xterm.js)
Click any **Agent Desk** (Apex, Alpha BE, Beta FE, Gamma QA, Delta, Zeta):
- A green-phosphor terminal powered by **xterm.js**.
- Runs a short list of real commands on your project and shows their real output: `test` (your test command, through the command guard), `git status`, `blast` and `audit`. Type `help` to see them.
- It isn't a shell: anything else is refused. Over HTTP with `devsquad up`, or WebSockets (`ws://localhost:8080/ws/terminal/{agent_id}`) with `devsquad up --fastapi`.

### 7. 🚨 Chaos Lab (Server Rack Outage Simulator)
Click the **Industrial Server Rack** on the work floor. **This is a simulation for practice: nothing runs on your project.**
- Injects simulated production/staging outages: `FLAKY_ENDPOINT`, `LATENCY_SPIKE`, `CIRCUIT_BREAKER_TRIP`, `SCHEMA_DRIFT`, `DB_LOCK_CONTENTION`.
- **Proposed fixes**: For each simulated fault you get a resilience pattern (exponential backoff with jitter, circuit breakers, schema adapters) with a template patch and regression test, marked unverified because nothing was run.

### 8. 🛡️ Cyber Bunker & Security Vault (pattern scan)
Click **Quality → Vault** in the topbar:
- Audits repo files and staged PRs for **Secret Leaks** (Anthropic, OpenAI, GitHub, AWS keys), **unsafe DOM sinks** (`innerHTML`, `eval`), **Command Injections**, and **OWASP Top 10** risks.
- Gives a **Security Score (0-100)** with a suggested fix per finding, or `NOT_SCANNED` when there were no files to read. It's a pattern scan, not a penetration test.

### 9. 🔀 Local Model Router (Ollama / vLLM)
Click **Tools → Local AI** in the topbar:
- Lists the models Ollama or vLLM serve on your computer (Qwen 2.5 Coder, DeepSeek-Coder, Llama 3…). DevSquad never calls a cloud model; with none found, agents use templates and it suggests one to pull.
- An **estimated savings** figure: local tokens priced at frontier API rates.

### 10. 🖨️ Engineering Artifacts Engine & Living ADR Publisher
Click **Build → ADRs** in the topbar:
- **Architecture Decision Records**: Writes standard ADRs (`docs/adr/`) from the title, context, decision and consequences you give.
- An OpenAPI extractor and a changelog generator exist in `devsquad/core/artifacts.py`, but nothing in the Studio or CLI calls them yet.

### 11. 🔌 Multi-Agent MCP Desk Hub (Model Context Protocol)
Click **Tools → MCP Hub** in the topbar:
- Model Context Protocol (MCP) JSON-RPC 2.0 tool router for individual agent desks.
- Assign tools (`run_test_suite`, `ast_blast_radius`, `flaky_stress_runner`, `security_audit`) to specific personas. Each one does the real work on your project and reports what it found.

### 12. 🎯 Spec-to-Code Roadmap Projector (PRD to DAG)
Click **Build → Roadmap** in the topbar:
- Ingests raw Product Requirement Documents (PRDs) or feature stories.
- Turns its headings and bullets into tasks for Alpha, Beta, Delta and Gamma, with an order to do them in, a Mermaid **dependency graph (DAG)** and estimated token budgets. It doesn't dispatch the tasks.

### 13. 👻 Flaky Test & Race Condition Isolation Chamber
Click **Quality → Flaky Tests** in the topbar:
- Runs your real test command 5 to 50 times in the project, each run with a different `PYTHONHASHSEED`, and shows which runs passed and failed.
- Tells a flaky test (sometimes fails) apart from a broken one (always fails), shows the failing output, and gives the command to replay the first failure.
- Suggests a likely cause only when the output has a clear clue, such as a timeout or a refused connection.

### 14. 📸 Visual QA & Accessibility Checks
Click **Quality → Visual QA** in the topbar:
- Reads your project's `index.html` for four common problems: small tap targets (<44x44px), icon buttons without labels, images without dimensions (layout shift) and mobile overflow risks.
- It doesn't render the page and isn't a full WCAG 2.1 AA audit. With no `index.html` it says nothing was checked.

### 15. 📋 The Review Desk
- Quarantined staging deck managing all proposed changes.
- See whether each change is **PROVEN** (its test failed before and the suite passes after), **FAILING**, **UNPROVEN** or **NOT TESTED**, with the test output and syntax-colored unified diffs.
- 1-click **Apply to Workspace** and **Rollback**. Rollback puts changed files back and deletes the ones the change created. Both refuse if you've edited one of those files since. Unproven or still-failing changes ask you to confirm first.

---

## 👥 The Squad

DevSquad breaks engineering work across four specialized personas:

```
┌──────────────┐     ┌──────────────┐     ┌──────────────┐     ┌──────────────┐
│  📐 APEX     │ ──▶ │  💻 ALPHA    │ ──▶ │  🧪 GAMMA    │ ──▶ │  🌿 DELTA    │
│  Lead        │     │  Senior      │     │  QA & Test   │     │  DevOps &    │
│  Architect   │     │  Engineer    │     │  Specialist  │     │  Release     │
│              │     │              │     │              │     │              │
│  Drafts spec │     │  Implements  │     │  Runs local  │     │  Prepares    │
│  & contracts │     │  clean code  │     │  test suite  │     │  git branch  │
└──────────────┘     └──────┬───────┘     └──────┬───────┘     └──────────────┘
                            ▲                    │
                            └──── Auto-Healer ───┘
                                  (On Test Fail)
```

1. **Apex (Lead Architect)**: Reads the repository structure, conventions, and rules. Decomposes your goal into a clean specification (`spec.md`) and contract definition.
2. **Alpha (Senior Engineer)**: Implements modular, production-ready code fulfilling Apex's spec while adhering to your codebase style.
3. **Gamma (QA Specialist)**: Writes comprehensive test suites and **executes your local test runner in a background subprocess**. If tests fail, Gamma guides Alpha through an iterative auto-healing loop.
4. **Delta (DevOps Engineer)**: Suggests a git branch name and a conventional commit message for the change.

---

## 🚀 Quickstart

DevSquad needs **Python 3.10+** and no other packages.

**1. Install it once**

```bash
git clone https://github.com/sanjaydep1996/devsquad.git
cd devsquad
python3 -m venv .venv && source .venv/bin/activate
pip install -e .
```

**Install it from this repository, not with `pip install devsquad`.** The `devsquad` package on PyPI is a different project by someone else.

This puts a `devsquad` command in that virtual environment (`python -m devsquad` works too). In a new terminal, run `source ~/devsquad/.venv/bin/activate` again (use your clone's path), or call `~/devsquad/.venv/bin/devsquad` directly.

**2. Run it in your own project**

```bash
cd ~/code/your-project
devsquad init        # what DevSquad sees: languages, test runner, files
devsquad up          # the Studio at http://localhost:8080
```

DevSquad works on the folder you start it in. Its runs, plans and settings go in `.devsquad/` in that folder, so add `.devsquad/` to your `.gitignore`. Nothing else in your project changes until you click **Apply** on the Review Desk (or run `devsquad apply`), and `devsquad rollback` undoes it (unless you've edited those files since, which it tells you).

**3. Add a free local model (optional)**

```bash
ollama pull qwen2.5-coder:7b     # https://ollama.com
```

DevSquad uses Ollama when it is running, with the model you have: `qwen2.5-coder:7b` if it's there, else another coding model, else another one that writes text, the bigger first. `DEVSQUAD_MODEL`, or `--model` on the command line, names one, and DevSquad never swaps that for another. It chooses again for every run, so you can start Ollama or download a model while DevSquad is running. Models that Ollama runs on its own servers (`...-cloud`) are never used, also when you name one, because your code would leave your computer: DevSquad says so and sends nothing. LM Studio and other OpenAI-compatible local servers work too: `DEVSQUAD_PROVIDER=openai-compatible` (default address `http://localhost:1234/v1`, or set `DEVSQUAD_LOCAL_LLM_URL`). With no model, the agents fall back to fixed templates. On a slow computer, `DEVSQUAD_MODEL_TIMEOUT` sets how many seconds to wait for one answer (default 300). A test run may take two minutes; `DEVSQUAD_TEST_TIMEOUT` (in seconds) allows more.

| Works without a model | Needs a model to be useful |
| --- | --- |
| Review Desk (diffs, apply, rollback), command guard, contract drift, flaky tests, git bisect, licences & SBOM, UAE data guard, standups, test data, alerts, task board, flight recorder, replay | Run a relay (`devsquad task`), fix failing tests (`devsquad fix`), fresh-eyes review, plan then build, new app, research desk, code review |

**FastAPI and WebSockets (optional):** `pip install -e ".[server]"`, then `devsquad up --fastapi`. It doesn't have every route yet (no tasks from the chat, no relays and no Review Desk there); `devsquad up` is the full Studio. See [docs/STATUS.md](docs/STATUS.md).

Open `http://localhost:8080` to access the **DevSquad Studio**:
- **Virtual Office Floor**: Watch Apex, Alpha, Beta, Gamma, Delta, and Zeta collaborate in real-time.
- **Swarm**: Watch your own run, [acted out by 320 robots](#-watch-your-run-the-swarm).
- **Terminal Sidecar**: Click any desk to open a terminal that runs a few real commands on your project (`help` lists them).
- **The Negotiation Table**: Click the conference room to merge two agents' versions of a file, with what was kept and dropped spelled out.
- **The Review Desk**: Inspect side-by-side diffs and the proof behind each change, then click **"Apply to Workspace"** or **"Rollback"**.
- **Server Rack & Chaos Lab**: Practise on simulated outages (nothing runs on your project).
- **Interactive Whiteboard**: Click the back wall whiteboard to see which files import what you changed.

---

## 🕹️ CLI Usage

Prefer working directly in the terminal? DevSquad provides clean, intuitive CLI commands:

```bash
# 1. See what DevSquad finds in your current repo
devsquad init

# 2. Dispatch an autonomous feature relay
devsquad task "Add rate limiting middleware with unit tests"

# 3. Inspect staged diffs and test results in the terminal
devsquad review

# 4. Apply the verified staged diffs to your live workspace
devsquad apply <task_id>

# 5. Undo it if needed (deletes files the change created; refuses if you've edited the files since)
devsquad rollback <task_id>

# Several DevSquads on one project
devsquad swarm add "Add CSV export" --file src/export.py
devsquad swarm next
devsquad swarm status

# v0.7: licences, UAE data, standups and test data (deps and uae-scan exit 1 on a finding, for CI)
devsquad deps --sbom sbom.cdx.json
devsquad uae-scan
devsquad standup
devsquad testdata schema.sql --rows 50
```

---

## 🚀 DevSquad Studio v0.4.0 Capabilities

### 1. 🌐 Local AI Discovery
- **Tool detection**: Reports which AI tools are installed on your computer (`claude`, `gemini`, `cursor`, `aider`, `ollama`) and which local Ollama models you have.
- **Free AI only**: Agents run on Ollama or another model server on your computer, or in template mode. Paid cloud APIs are not used, and API keys in your shell are ignored.
- **Workspace context**: Reads `CLAUDE.md`, `.cursorrules` and `.aider.conf.yml` when present.

### 2. 🔮 Flight Recorder & Incident Blackbox (Interactive RCA & Time Machine)
- **Session ledger**: Every relay stage (plan, code, tests, healing, staging) is recorded to an append-only JSONL file in `.devsquad/flight_recorder/`.
- **Time Machine Scrubber**: Step backward or forward through a run to see what each agent did and which files changed.
- **Factual post-mortems**: Pick a run and write its post-mortem, built only from what was recorded: what failed, where, the test command, the files changed and the timeline. It says plainly when the root cause isn't known, and when nothing failed.
- **Save as Markdown or PDF**: post-mortems, run replays (Session Replay) and plans (Workshop) download as `.md` or `.pdf`. The PDF writer uses the standard library only.

### 3. 🧬 Autonomous Git Bisect & Regression Teleporter
- **Real binary search**: Runs your own test command on past commits, in a scratch git worktree, to find the first commit where it fails. Each commit has a time limit.
- **Never touches your work**: Your branch, working tree and uncommitted changes stay as they are, and the scratch worktree is removed afterwards.
- **Honest results**: If the newest commit passes it says there's no regression; if the oldest commit checked also fails it says the bug is older. It suggests a revert only for a confirmed culprit, and asks you to check the diff first.

---

## 🧰 DevSquad Studio v0.5.0: the Workshop

Click **Workshop** in the topbar. Everything below works in template mode and gets smarter with a local Ollama model. Nothing uses paid AI.

<p align="center">
  <img src="docs/screenshot-workshop.jpg" alt="The Workshop task board with Backlog, In progress, Review Desk and Merged columns" width="100%" />
</p>

### 1. 📋 Task board, with GitHub Issues sync
- Four columns: **Backlog**, **In progress**, **Review Desk** and **Merged**. Each card is a Markdown file in `.devsquad/tasks/`, so the board lives in git next to the code.
- **Assign to squad** runs the agents on a card. It moves to In progress, then to the Review Desk with its run attached. If the run fails, the card goes back to the Backlog with the reason.
- **Sync GitHub issues** adds open issues as cards using the `gh` CLI. It only reads issues; it never closes or edits them.

### 2. 🗺️ Plan, then build
- Describe a feature. Apex proposes tasks with owners, risks and questions you should answer first. With attached files, Apex reads them.
- Edit, remove or add tasks, then approve. Approving only adds cards to the board; nothing is built until you assign a card.
- Save the plan as Markdown or PDF to share it.

### 3. 🏗️ New app from one sentence
- "Build me an inventory app with login" becomes a FastAPI + SQLite app with sign-up, login (salted PBKDF2), per-user records, a responsive page, six passing tests, a README and a first ADR.
- The model only decides what the app stores (name, record, fields). The code comes from tested templates, so the app runs and its tests pass every time.
- Apps are staged in `.devsquad/greenfield/` and copied only into a new or empty folder you choose.

### 4. 🚢 DevOps desk
- Delta reads the project (dependencies, framework, start command, test runner, port) and every `os.getenv`, `os.environ`, and `process.env` it uses.
- Drafts a multi-stage non-root `Dockerfile`, `.dockerignore`, `docker-compose.yml`, GitHub Actions CI, Cloud Run and Kubernetes manifests, and `.env.example`, where secrets are left blank and each variable lists the files that use it.
- Preview each file, tick the ones you want, and add them. Existing files are kept unless you choose to replace them.

### 5. ✅ Setup
- Says which model DevSquad uses, and checks for Ollama, a coding model (`qwen2.5-coder:7b` is recommended), an optional vision model, git and pytest, and says the next step for each gap. Models can be downloaded from the panel.

### 6. 🧭 Know-how: agents decide from field guides
- Each teammate keeps field guides with fundamentals and a decision rule per entry: **Architecture**, **Backend**, **Frontend**, **Testing**, **DevOps**, **Security**, **Docs** and **Research** (which user-research method answers which question, interview guides, usability tests, synthesis, success metrics).
- When a task is assigned, each agent looks up the entries that fit (local keyword matching, free and offline), puts them in its prompt, and records its decisions with the guide each came from. You see them in the run log ("Drawing on…"), in the run's `decisions.md`, in every plan, and on the desk card.
- This works in template mode too, so the team decides sensibly even with no AI connected. Add your own team's rules as Markdown files in `.devsquad/knowledge/`, and the agents use them alongside the built-in ones.

### 7. 🔬 Research desk
- Ask what you want to learn from your users ("Why do people drop off at checkout?"). The method is chosen from the Research guide: interviews, a usability test, a survey, card sorting, a diary study or an A/B test, with the sample size and timeline.
- You get a study you can run: who to recruit, the session script, how to make sense of the results and how you'll know it worked. Save it as Markdown or PDF. A local model, if you have one, adds questions tailored to your study.

### 8. 🎓 The team learns from your reviews
- In the Review Desk, **Teach the team**: say whether to keep doing something or avoid it, and why. The reason becomes a rule in `.devsquad/knowledge/learned-<field>.md`, and the agents use it from the next task, naming the review it came from. You can reject the change at the same time.

### 9. 🚀 Ship from the Review Desk
- **Ship…** shows exactly what will happen first: the branch, the files, the commit message and the pull request text (with the run's decisions and test result). Nothing happens until you confirm.
- It commits in a separate git worktree, pushes the branch and opens the pull request with `gh`. Your working copy, current branch and uncommitted work are never touched.

### 10. 🧪 Code review agent
- **Quality → Code review** (or **Review code** in the Review Desk): Gamma reviews your uncommitted changes, a branch, a pull request or a staged run. It reads only the added lines and flags secrets, string-built SQL and shell commands, weak password hashing, disabled TLS checks, unsafe HTML, swallowed errors, missing timeouts, images without alt text, clickable divs, `:latest` images, TODOs and code changes without tests. Each finding names its field guide; accept or dismiss it.

### 11. 🧭 Guided tour
- On your first visit an eight-step tour shows the team, the board, the Workshop, the Review Desk and the lounge. Take it again any time from **Tools → Take the tour**.

### 12. 📄 Agents read PDFs and images
- The text inside PDFs is extracted (standard library only) and given to the agents. Scanned PDFs are pictures of text and can't be read yet.
- Images and mockups are described by a local vision model such as `llava` when one is installed.

---

## 🧭 DevSquad Studio v0.6.0: proven changes across your repos

Version 0.6 is about trust: every change has proof behind it, nothing destructive runs without you, and one change can span your frontend and backend.

### 1. ✅ Proven TDD
Gamma writes the test **before** the code and runs it against today's code: it has to **fail**. If it passes, it doesn't test the goal, so Gamma rewrites it once. Only then does Alpha write the code, with the failing test in front of it, until the whole suite passes. Tests run in a throwaway copy of your project (dependency folders are linked, not copied), so your files are never touched. The Review Desk shows both runs side by side. A change whose test never failed is marked **not proven** and can't be applied by accident (`devsquad apply --force` if you still want it).

### 2. 🛑 Command guard
Every command DevSquad runs for you (test commands, the flaky test chamber, git bisect) is checked first. `rm -rf`, `git reset --hard`, `git clean -f`, force pushes, `curl | sh`, `sudo`, disk writes and package publishing are stopped and logged. Commands are read like a shell reads them, including `sh -c '…'` and the `pretest`/`test` scripts behind `npm test`. Allow an exact command once you've looked at it: **Tools → Command guard**, or `devsquad guard allow "…"`.

### 3. 👀 Fresh-eyes reviewer
After the tests, a second reviewer sees **only the goal and the diff**, never the coder's spec or reasoning, so it doesn't share the coder's blind spots. Its findings sit next to Gamma's pattern review on the Review Desk. It needs a local model; with templates it says it was skipped.

### 4. 🩹 Fix my failing test
**Quality → Fix failing tests**, or `devsquad fix`. The tests run in a sandbox; the failure is traced to the code file it points at (the traceback first, then what the failing test imports), and Alpha fixes that code, never the tests, until the suite passes. The original failure is the proof.

### 5. 🌐 Multi-repo workspace
List your repos in `.devsquad/workspace.json` (or **Workshop → Workspace**, or `devsquad workspace add web ../web frontend`). One goal runs in every repo, each with its own staged change and tests, and the group is applied only when every repo is green.

```json
{"repos": [{"name": "web", "path": "../web", "role": "frontend"},
           {"name": "api", "path": "../api", "role": "backend"}]}
```

### 6. 🔗 Contract drift guard
Reads backend endpoints from OpenAPI files and from FastAPI, Flask, Django, Express and Spring routes, and frontend calls from `fetch`, axios and HttpClient. `/users/{id}`, `/users/:id`, `/users/<int:pk>` and `` `/users/${id}` `` are the same endpoint. It flags calls with no endpoint or the wrong method, and warns when a staged backend change removes an endpoint the frontend still calls. `devsquad contracts` exits 1 on drift, so it works in CI. It compares methods and paths, not request or response fields.

## 🛰️ DevSquad Studio v0.7.0 "Nexus": compliance and the team around the code

### 1. 🎙️ Standups
**Tools → Standup**, or `devsquad standup`. Apex, Alpha, Beta and Gamma each get about 30 seconds, written from the last day and a half of commits, the task board and test runs. Press Play to hear them in your browser's voices.

### 2. 🧪 Test data
**Tools → Test data**, or `devsquad testdata schema.sql`. Paste SQL `CREATE TABLE` statements or Pydantic / dataclass models and get realistic rows: UAE names, mobiles, Emirates IDs and IBANs that pass their checksums but belong to no one. The same seed always gives the same data. Add edge-case rows (empty strings, Unicode, SQL-injection strings, limits) for fuzzing.

### 3. 📜 Licences & SBOM
**Quality → Licences & SBOM**, or `devsquad deps`. Every direct dependency's licence, read from what is installed, against your project's licence: GPL or AGPL in an MIT project is a conflict and `devsquad deps` exits 1. Download a CycloneDX 1.5 SBOM, or `devsquad deps --sbom sbom.cdx.json`.

### 4. 🇦🇪 UAE data guard
**Quality → UAE data guard**, or `devsquad uae-scan`. Finds Emirates IDs and UAE IBANs (checksums checked, so random numbers aren't flagged), UAE mobiles and TRNs in your code. Only the last digits are shown. Ones printed or logged are marked high, since logs are where personal data leaks under the UAE PDPL. Every change the agents stage is checked too, on the Review Desk.

### 5. 🔔 Alerts
**Tools → Alerts**. Slack, Discord, Telegram or desktop notifications when a run is ready for review, a run's tests fail, or a change is applied. Webhooks stay in `.devsquad/` on your computer and are shown masked.

## ✅ DevSquad v0.7.1: honest results

A check that ran nothing never reports a pass, and a failure never rolls up into one.

- **The terminal runs real commands**: `test`, `git status`, `blast` and `audit` on your project, with their real output. Anything else is refused.
- **The Bug fixer proves its fix**: a reproduction test that must fail first, then a fix until the suite passes, the same as a relay.
- **No made-up scores**: the Studio shows cost and token numbers only from your own `data/usage.json`, and "No usage data" without one. The security scan, accessibility check and blast radius say "not scanned", "not checked" or `UNKNOWN` when they had nothing to look at, and the MCP tools do the real work.
- **A missing test runner is "not run"**, never a failing test, and a run where no tests ran, or every one was skipped, is never green, whether it's pytest, npm, Jest, Vitest, Mocha, Go or Cargo.
- **What works today, what's partial and what's a simulation**: [docs/STATUS.md](docs/STATUS.md).

## 🏙️ DevSquad v0.8.0: an office and city built in Blender

The 3D office's furniture, floors and the city outside are now modelled in [Blender](https://www.blender.org/) (free) by one script, `tools/blender/build_office_city.py`, instead of boxes and drawn textures.

- **Furniture**: desks with a steel frame, drawer unit, fabric privacy screen, monitor, keyboard and mouse; task chairs with a five-star base, gas lift, curved back and arms; snake plants and fiddle-leaf figs; sofas with cushions and pillows; the meeting table and the lounge. Each model is the size of the box it replaces, so people still sit and walk where they did. Cycles bakes the soft shadows where parts meet (under keys, in drawer gaps, between cushions) into the models.
- **Floors**: oak planks with grain and joints, and carpet tiles laid in alternate directions, both seamless.
- **City**: tower facades modelled floor by floor (mullions, slabs, recessed glass, lit rooms) and baked into textures, with day reflections of the sky and lit offices at night; a plant room, chillers and a mast on every roof.
- **The Burj Khalifa**, after its public plans and photos: a Y-shaped plan (three wings round a hexagonal core, with deep corners between them), 27 setbacks that climb in a spiral as each wing steps back in turn, silver glass between vertical steel fins, three pinnacles and the spire, 828 m. A simplified model, at the size the old one had on screen.
- **Nothing passes through anything**: the camera can't end up inside the reef tank, the rack, furniture, walls or people (glass walls and the glass roof stay see-through), and the fish keep their whole bodies inside the water and clear of the stones, corals and each other.
- **Only the look**: what each agent does, every number and every click works as before.
- **Light**: about 2.8 MB in `devsquad/web/models/office/` and `models/city/`. Phones, low-memory devices, `?blender=off` and any page where a file doesn't load keep the built-in look.

Rebuild the files after changing the script (about 6 minutes; `-- furniture`, `-- floors` or `-- city` builds one part):

```bash
blender -b --factory-startup -P tools/blender/build_office_city.py
```

## 🤝 Several DevSquads on one project (first version)

You and your teammates each run DevSquad on your own computer, on your own copy of one git project. They share a board, and **no two ever work on the same card or the same file**.

```bash
devsquad swarm add "Add subtract to the calculator" --file calc.py   # put a card on the shared board
devsquad swarm next                                                  # take a free card, build it, and offer to push it
devsquad swarm status                                                # who is working on what
devsquad swarm done add-subtract-to-the-calculator-1a2b3c            # after the merge: free its files
```

- **Every card starts from the newest shared version**, in a clean copy of the project's main branch. What you're editing, files only you have and commits you haven't shared never get into the work, and you can go on working meanwhile. Your installed packages are used, and `.env` files with their secrets replaced.
- **Older tests are never replaced.** If the test file already has tests, the new one goes into a file next to it.
- **It uses the git server you already have** (`origin`). Everyone needs permission to push there. Cards and claims are small hidden entries under `refs/devsquad/`, not branches.
- **Only proven work is pushed**, as its own `swarm/…` branch, and only after you say yes (`--yes` skips the question). The branch and the card change in one step, so one card never ends in two branches. Nothing is merged for you. If the GitHub CLI is signed in, it also opens the pull request.
- **A computer that goes silent doesn't block anyone**: its card is free again after 30 minutes (`--minutes`). The same goes for a question that nobody answers.
- **`done` checks that the work is merged.** With `--force` it also clears work that isn't wanted, or a card of a computer that is gone for good.
- **What the others can see**: a card's title, text, files and your git name, and the branch you push. Not your `.env`, your alert tokens or your allowed commands.
- **It stops before it starts** when no AI model is running here, or when the git server can't be reached.

**Got a big request?** Let Claude split it into cards that don't get in each other's way. In Claude Code:

```
/plugin marketplace add sanjaydep1996/devsquad
/plugin install devsquad-swarm@devsquad
```

Then ask: *"Split this into cards for the swarm: customers can use a discount code at checkout."* You see the plan first, and nothing goes on the board before you say yes. More in [swarm-skills](swarm-skills/README.md).

It's for people who trust each other: anyone who can push to the project can add cards, and the agents work from their text. It was tested on one computer with a local git server: on DevSquad's own code, and with eight DevSquads at once. GitHub, a real model and real teams haven't been tried yet.

## 🌐 Free demo website on Cloudflare

The Studio can be published as a free demo website on Cloudflare. **It isn't online at the moment.** Everything is set up in `wrangler.jsonc`:

- **Free:** it serves static files only, with no Worker script, and Cloudflare serves static files free and without limit on every plan. The site is a few dozen files against the Free plan's 20,000, and the largest 3D model is well under the 25 MiB limit. `tests/test_cloudflare_site.py` checks both.
- **The full 3D office:** it includes the rigged people and the Blender office and city, and the Swarm with its 80 recordings.
- **Honest data:** the repository's mock `data/usage.json` is left out, so the page shows no cost or token numbers ("No usage data") instead of made-up ones.
- **What needs your computer:** agents, relays, tests and the terminal run with `devsquad up`; on the website those panels say they're not connected.

To publish it (once, by the repository owner):

1. In the Cloudflare dashboard, open **Workers & Pages**, then **Create**, then **Import a repository**, and pick this repository.
2. Keep the default deploy command (`npx wrangler deploy`) and leave the build command empty: `wrangler.jsonc` runs the build.
3. Every push to `main` then updates the site. A custom domain is optional and is the only part that costs money.

To try the same build locally: `npx wrangler dev` (serves http://localhost:8787).

The [Swarm's public page](https://devsquad-swarm.sanjaydeep22ai.workers.dev) is a website of its own, with its settings in `cloudflare/swarm`. From its next publishing on, it's made from the same files as the Swarm in DevSquad. To publish it: `npx wrangler deploy`, in that folder.

## 🧪 Testing & Verification

Unit tests cover repo scanning, diff computation, task staging, blast-radius analysis, worktrees, the Bug fixer, the relay, flight recording, git bisect, and the rule that a check which ran nothing never reports a pass (`tests/test_honest_results.py`). CI runs them twice on Python 3.10–3.13: with the standard library only, and with FastAPI installed, where FastAPI tests may not be skipped.

```bash
python3 -m unittest discover tests -v
```

---

## 🏛️ Architecture & Principles

- **[ADR 0001: Autonomous Relay Architecture & The Review Desk](docs/adr/0001-autonomous-relay-and-staging-desk.md)**
- **Free AI only**: Agents use Ollama or another model server on your computer, or template mode. No paid cloud APIs, and no API keys needed.
- **Zero Hallucinated Clobbering**: No agent writes directly to your git working tree without staged approval.

---

## 📄 License & Attribution

DevSquad is open-source software licensed under the **[MIT License](LICENSE)**.

```text
MIT License

Copyright (c) 2026 Sanjaydeep Gowrishankar

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

Created and maintained with ❤️ by **[Sanjaydeep Gowrishankar](https://github.com/sanjaydep1996)**.
