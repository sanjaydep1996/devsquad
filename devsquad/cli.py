# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""DevSquad Command-Line Interface."""

import argparse
import errno
import json
import os
import pathlib
import sys
import webbrowser
from typing import List, Optional

from . import __version__
from .core.claims import ClaimError, Claims, when
from .core.context import RepoContextEngine
from .core.diff import DiffEngine
from .core.staging import StagingDeck
from .llm.factory import get_provider
from .llm.providers import TemplateProvider
from .runtime.relay import AutonomousRelay
from .runtime.team import Team
from .server.server import start_studio_server


def fail(message: str, code: int = 1) -> int:
    """Says what went wrong on stderr, so scripts can tell it from results."""
    print(f"\n{message}\n", file=sys.stderr)
    return code


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="devsquad",
        description="DevSquad: Local-first autonomous AI engineering studio for real-world codebases.",
    )
    p.add_argument("--version", action="version", version=f"devsquad {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    # init
    sub.add_parser("init", help="Inspect active repository and initialize DevSquad configuration")

    # task
    p_task = sub.add_parser("task", help="Execute an autonomous feature relay (Spec -> Code -> Test -> Git Branch)")
    p_task.add_argument("goal", help="Engineering goal or feature description (e.g., 'Add JWT refresh rotation')")
    p_task.add_argument("--file", dest="target_file", help="Explicit target file to implement")
    p_task.add_argument("--test-file", dest="test_file", help="Explicit test file to verify")
    p_task.add_argument("--provider", choices=["ollama", "openai-compatible", "template"], help="Free AI provider (default: Ollama if running, else template)")
    p_task.add_argument("--model", help="Model to use, by name (default: DEVSQUAD_MODEL, else qwen2.5-coder:7b, else another one you have)")

    # up
    p_up = sub.add_parser("up", help="Launch DevSquad Studio web interface and live virtual office")
    p_up.add_argument("--port", type=int, default=8080, help="Port to listen on (default: 8080)")
    p_up.add_argument("--no-browser", action="store_true", help="Don't auto-open browser")
    p_up.add_argument("--fastapi", action="store_true", help="Launch via FastAPI & Uvicorn with WebSockets")

    # review
    p_review = sub.add_parser("review", help="Inspect staged tasks, test results, and unified diffs")
    p_review.add_argument("task_id", nargs="?", help="Specific task ID to review")

    # apply
    p_apply = sub.add_parser("apply", help="Apply staged task diffs directly to the repository")
    p_apply.add_argument("task_id", help="Task ID to apply")
    p_apply.add_argument("--force", action="store_true", help="Apply even though it isn't proven (its test never failed, or no tests ran) or its tests still fail")

    # rollback
    p_rollback = sub.add_parser("rollback", help="Undo an applied task (refused if its files changed since)")
    p_rollback.add_argument("task_id", help="Task ID to rollback")

    # v0.6
    p_fix = sub.add_parser("fix", help="Fix failing tests: finds the code the failure points at and fixes it (never the tests)")
    p_fix.add_argument("--command", dest="test_command", help="Test command to run (default: the project's own)")
    sub.add_parser("contracts", help="Check frontend API calls against backend endpoints (contract drift guard)")
    p_ws = sub.add_parser("workspace", help="Work across several repos listed in .devsquad/workspace.json")
    p_ws.add_argument("action", choices=["list", "add", "run", "apply"], help="list repos, add a repo, run a goal in all repos, or apply a group")
    p_ws.add_argument("args", nargs="*", help="add: NAME PATH ROLE · run: \"GOAL\" · apply: GROUP_ID")
    p_ws.add_argument("--force", action="store_true", help="apply: even if a repo isn't green or a contract breaks")
    p_guard = sub.add_parser("guard", help="See commands the command guard blocked, or allow one")
    p_guard.add_argument("action", choices=["list", "allow", "forget"], nargs="?", default="list")
    p_guard.add_argument("command_text", nargs="?", help="The exact command to allow or forget")

    # v0.7
    p_deps = sub.add_parser("deps", help="Check dependency licenses against the project's (exits 1 on a copyleft conflict)")
    p_deps.add_argument("--sbom", metavar="FILE", help="Also write a CycloneDX 1.5 SBOM to FILE")
    sub.add_parser("uae-scan", help="Find Emirates IDs, UAE IBANs, mobiles and TRNs in the code (exits 1 if any)")
    p_swarm = sub.add_parser("swarm", help="Several DevSquads on one project: share a board, and never work on the same card or file")
    swarm = p_swarm.add_subparsers(dest="swarm_command", required=True)
    p_add = swarm.add_parser("add", help="Put a card on the shared board")
    p_add.add_argument("title", help="What you want built")
    p_add.add_argument("--file", required=True, help="The file this card changes. Nobody else can change it meanwhile")
    p_add.add_argument("--test-file", default="", help="Its test file (default: tests/test_<name>.py)")
    p_add.add_argument("--body", default="", help="Anything else the agents should know")
    p_next = swarm.add_parser("next", help="Take a free card, run the agents on it, and hand in proven work as a branch")
    p_next.add_argument("--yes", action="store_true", help="Push proven work without asking")
    p_next.add_argument("--minutes", type=int, default=30, help="A card is free again this long after a computer goes silent (default: 30)")
    p_next.add_argument("--provider", type=str, default=None, help="AI provider")
    p_next.add_argument("--model", type=str, default=None, help="Model override")
    p_status = swarm.add_parser("status", help="Who is working on what")
    p_status.add_argument("--json", action="store_true", help="The same for programs")
    p_done = swarm.add_parser("done", help="After the merge: remove a card and free its files")
    p_done.add_argument("card", help="The card's name, from `devsquad swarm status`")
    p_done.add_argument("--force", action="store_true", help="Also if it isn't merged (the work isn't wanted), or if someone seems to be working on it (that computer is gone)")
    p_standup = sub.add_parser("standup", help="Each agent's 30-second standup from commits, cards and test runs")
    p_standup.add_argument("--hours", type=int, default=36, help="Look back this many hours (default: 36)")
    p_data = sub.add_parser("testdata", help="Seed data from SQL CREATE TABLEs or Pydantic models, saved to .devsquad/synthetic/")
    p_data.add_argument("schema", help="File with the schema")
    p_data.add_argument("--rows", type=int, default=10, help="Rows per table (default: 10)")
    p_data.add_argument("--seed", type=int, default=42, help="Same seed, same data (default: 42)")
    p_data.add_argument("--fuzz", action="store_true", help="Add edge-case rows and fuzz-cases.json")

    return p


def run_init() -> int:
    root = pathlib.Path.cwd()
    engine = RepoContextEngine(root)
    meta = engine.analyze()

    print(f"\n\033[1;36m🛡️ DevSquad initialized for:\033[0m \033[1m{root.name}\033[0m")
    print(f"• Detected Languages:  {', '.join(meta.languages) or 'generic'}")
    print(f"• Total Files Scanned: {meta.total_files}")
    if meta.test_runners:
        print(f"• Active Test Harness: {' '.join(meta.test_runners[0].command)}")
    else:
        print("• Active Test Harness: None detected (defaulting to unittest)")
    if meta.rule_files:
        print(f"• Rules & Guidelines:  {', '.join(meta.rule_files)}")

    # Create .devsquad folder
    ds_dir = root / ".devsquad"
    ds_dir.mkdir(parents=True, exist_ok=True)
    cfg = ds_dir / "config.json"
    cfg.write_text(json.dumps({
        "repo_name": root.name,
        "languages": meta.languages,
        "test_command": meta.test_runners[0].command if meta.test_runners else ["pytest"],
    }, indent=2), encoding="utf-8")

    print(f"\n\033[1;32m✓ Repository ready for autonomous engineering with DevSquad!\033[0m\n")
    return 0


def run_task(args: argparse.Namespace) -> int:
    if not args.goal.strip():
        return fail("Say what you want built: the goal is empty.", code=2)
    root = pathlib.Path.cwd()
    provider = get_provider(provider_type=args.provider, model=args.model)

    print(f"\n\033[1;36m🚀 DevSquad Autonomous Relay: '{args.goal}'\033[0m")
    print(f"• Provider: \033[1;33m{provider.provider_name}\033[0m ({provider.model})")
    if provider.note:
        print(f"• \033[1;33m{provider.note}\033[0m")
    print("-" * 65)

    def on_event(agent: str, event: str, data: dict):
        color = "\033[1;34m" if agent == "Apex" else "\033[1;36m" if agent == "Alpha" else "\033[1;32m" if agent == "Gamma" else "\033[1;33m"
        print(f"  {color}[{agent}]\033[0m {data.get('message', event)}")

    relay = AutonomousRelay(provider=provider, root=root, event_callback=on_event)
    try:
        staged = relay.run_task(
            goal=args.goal,
            target_file=args.target_file,
            test_file=args.test_file,
        )
    except KeyboardInterrupt:
        return fail("Stopped. Nothing in your project changed.", code=130)
    except Exception as e:
        return fail(f"The run failed: {e}\nNothing in your project changed.")

    print("-" * 65)
    status_icon = "✅" if staged.status == "tested_green" else "⚠️"
    print(f"{status_icon} \033[1mTask {staged.task_id} completed: status={staged.status}\033[0m")
    if staged.tdd:
        print(f"• Proven TDD: {staged.tdd.get('verdict', '')}")
    print(f"• Git Branch: \033[1;35m{staged.git_branch}\033[0m")
    print(f"• Diffs Staged: {len(staged.diffs)} file(s)")
    for d in staged.diffs:
        print(f"  - \033[1m{d.file_path}\033[0m (+{d.additions} -{d.deletions})")

    print(f"\n\033[2mTo review and apply changes to your workspace:\033[0m")
    print(f"  \033[1mdevsquad review {staged.task_id}\033[0m  OR  \033[1mdevsquad apply {staged.task_id}\033[0m\n")
    return 0 if staged.status == "tested_green" else 1   # scripts can rely on it: 0 only when it's proven


def run_up(args: argparse.Namespace) -> int:
    root = pathlib.Path.cwd()
    port = args.port
    url = f"http://localhost:{port}"

    if getattr(args, "fastapi", False):
        try:
            import uvicorn
            from .server.fastapi_app import create_app
            app = create_app(root)
            print(f"\n\033[1;36m🛡️ DevSquad Studio (FastAPI & WebSockets) online at:\033[0m \033[4;32m{url}\033[0m")
            print(f"• Repository: \033[1m{root.name}\033[0m")
            print(f"• WebSocket terminal and API active.")
            print(f"• Relays and the Review Desk aren't on the FastAPI server yet: use `devsquad up` for those (docs/STATUS.md).\n")
            if not args.no_browser:
                try: webbrowser.open(url)
                except Exception: pass
            uvicorn.run(app, host="127.0.0.1", port=port, log_level="info")
            return 0
        except ImportError:
            print("\033[1;33m⚠️ FastAPI/Uvicorn not installed. Falling back to built-in HTTP server.\033[0m")
            print("  To use it, run \033[1mpip install fastapi uvicorn websockets\033[0m in DevSquad's environment.")

    try:
        server = start_studio_server(root=root, port=port)
    except OSError as e:
        if e.errno not in (errno.EADDRINUSE, errno.EACCES):
            raise
        why = "is already in use, maybe by another DevSquad" if e.errno == errno.EADDRINUSE else "needs administrator rights"
        return fail(f"Port {port} {why}. Try another one: devsquad up --port {port + 1 if port >= 1024 else 8080}")

    print(f"\n\033[1;36m🛡️ DevSquad Studio online at:\033[0m \033[4;32m{url}\033[0m")
    print(f"• Repository: \033[1m{root.name}\033[0m")
    print(f"• Virtual Office, Review Desk, and Task Dispatcher active.\n")

    if not args.no_browser:
        try:
            webbrowser.open(url)
        except Exception:
            pass

    try:
        print("\033[2mPress Ctrl+C to stop studio.\033[0m")
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n\033[1;33mDevSquad Studio stopped.\033[0m")
    return 0


def run_review(args: argparse.Namespace) -> int:
    staging = StagingDeck(pathlib.Path.cwd())
    if args.task_id:
        task = staging.load_task(args.task_id)
        if not task:
            if args.task_id in staging.unreadable():
                return fail(f"Task {args.task_id} can't be read: {staging.staging_dir / args.task_id / 'manifest.json'} is damaged.")
            return fail(f"Task {args.task_id} not found.")
        tasks = [task]
    else:
        tasks = staging.list_tasks()
        damaged = staging.unreadable()
        if damaged:
            print(f"\n\033[1;33m⚠ Skipped, because their files are damaged:\033[0m {', '.join(damaged)}  (in {staging.staging_dir})", file=sys.stderr)

    if not tasks:
        print("\nNo staged tasks found. Run `devsquad task '<goal>'` first.\n")
        return 0

    print(f"\n\033[1;36m📋 DevSquad Staging Deck ({len(tasks)} tasks):\033[0m")
    for t in tasks:
        print(f"\n• \033[1m{t.task_id}\033[0m: {t.goal} [{t.status}]")
        print(f"  Branch: {t.git_branch} | Diffs: {len(t.diffs)}")
        for d in t.diffs:
            print(f"  📄 \033[1m{d.file_path}\033[0m (+{d.additions} -{d.deletions})")
            if d.patch_text:
                for line in d.patch_text.splitlines()[:15]:
                    color = "\033[32m" if line.startswith("+") else "\033[31m" if line.startswith("-") else "\033[2m"
                    print(f"     {color}{line}\033[0m")
                if len(d.patch_text.splitlines()) > 15:
                    print(f"     \033[2m... (+{len(d.patch_text.splitlines()) - 15} lines)\033[0m")
        uae = (t.review or {}).get("uae_data")
        if uae:
            print(f"  \033[1;33m⚠ UAE data:\033[0m {uae['summary']}")
            for f in uae.get("findings", [])[:10]:
                print(f"     {f['file']}:{f['line']}  {f['kind'].replace('_', ' ')} {f['masked']}  ({f['severity']})")

    print(f"\n\033[2mTo apply to workspace: devsquad apply <task_id>\033[0m\n")
    return 0


def run_apply(args: argparse.Namespace) -> int:
    staging = StagingDeck(pathlib.Path.cwd())
    try:
        results = staging.apply_task(args.task_id, force=args.force)
        print(f"\n\033[1;32m✓ Staged changes applied to codebase:\033[0m")
        for r in results:
            print(f"  • {r}")
        print(f"\n\033[2mTo rollback if needed: devsquad rollback {args.task_id}\033[0m\n")
        return 0
    except Exception as e:
        return fail(f"\033[1;31mFailed applying task {args.task_id}:\033[0m {e}")


def run_rollback(args: argparse.Namespace) -> int:
    staging = StagingDeck(pathlib.Path.cwd())
    try:
        results = staging.rollback_task(args.task_id)
        print(f"\n\033[1;33m✓ Rolled back task {args.task_id}:\033[0m")
        for r in results:
            print(f"  • {r}")
        print()
        return 0
    except Exception as e:
        return fail(f"\033[1;31mRollback failed for {args.task_id}:\033[0m {e}")


def run_fix(args) -> int:
    import shlex
    relay = AutonomousRelay(provider=get_provider(), root=pathlib.Path.cwd(),
                            event_callback=lambda agent, event, data: print(f"[{agent}] {event}: {data.get('message', '')}"))
    try:
        task = relay.fix_failing(command=shlex.split(args.test_command) if args.test_command else None)
    except ValueError as e:
        print(f"\n{e}\n")
        return 1
    print(f"\n{'✅' if task.status == 'tested_green' else '⚠️'} {task.task_id}: {task.tdd.get('verdict', '')}")
    print(f"• Changed: {', '.join(d.file_path for d in task.diffs)}. Review with `devsquad review {task.task_id}`.\n")
    return 0 if task.status == "tested_green" else 1


def run_contracts(args) -> int:
    from .core.workspace import Workspace
    report = Workspace(pathlib.Path.cwd()).contracts()
    print("\n" + report["summary"])
    for f in report["findings"]:
        print(f"  ✗ {f['message']}")
    print()
    return 1 if report["findings"] else 0


def run_workspace(args) -> int:
    from .core.workspace import Workspace
    ws = Workspace(pathlib.Path.cwd())
    try:
        if args.action == "list":
            for r in ws.status():
                print(f"  {r['name']:<14} {r['role']:<9} {r['branch'] or '-':<20} {', '.join(r['languages']) or '-':<18} {r['path']}")
            if not ws.configured():
                print("\n  Only this folder. Add repos with: devsquad workspace add NAME PATH ROLE")
        elif args.action == "add":
            if len(args.args) != 3:
                raise ValueError("Use: devsquad workspace add NAME PATH ROLE   (ROLE: frontend, backend, library or app)")
            current = json.loads(ws.file.read_text())["repos"] if ws.configured() else []
            ws.save([r for r in current if r["name"] != args.args[0]] + [{"name": args.args[0], "path": args.args[1], "role": args.args[2]}])
            print(f"  Added {args.args[0]}.")
        elif args.action == "run":
            group = ws.run(" ".join(args.args), provider=get_provider(), choose=get_provider,
                           event_callback=lambda agent, event, data: print(f"[{agent}] {event}: {data.get('message', '')}"))
            for m in group["members"]:
                print(f"  {m['repo']:<14} {m['status']:<14} {m['task_id']}")
            print(f"\n  {group['contracts']['summary']}\n  Apply all with: devsquad workspace apply {group['id']}")
        elif args.action == "apply":
            out = ws.apply_group(args.args[0] if args.args else "", force=args.force)
            print(f"  Applied in: {', '.join(out['applied']) or 'nothing left to apply'}.")
    except ValueError as e:
        print(f"\n{e}\n")
        return 1
    return 0


def run_guard(args) -> int:
    from .core.command_guard import CommandGuard
    guard = CommandGuard(pathlib.Path.cwd())
    if args.action in ("allow", "forget"):
        if not args.command_text:
            print("Give the exact command in quotes.")
            return 1
        (guard.allow if args.action == "allow" else guard.forget)(args.command_text)
        print(f"  {'Allowed' if args.action == 'allow' else 'Forgot'}: {args.command_text}")
        return 0
    for b in guard.blocked(20):
        print(f"  ✗ {b['command']}  ({b['rule']}: {b['reason']})")
    for a in guard.allowed():
        print(f"  ✓ allowed: {a}")
    return 0


def run_deps(args) -> int:
    from .core import dependency_guard
    root = pathlib.Path.cwd()
    report = dependency_guard.check(root)
    print(f"\n  {report['project'] or root.name} ({report['project_license'] or 'no license found'}): {report['summary']}")
    for i in report["issues"]:
        print(f"  {'✗' if i['severity'] == 'high' else '•'} {i['severity']}: {i['message']}")
    if args.sbom:
        path = dependency_guard.write_sbom(root, pathlib.Path(args.sbom))
        print(f"  SBOM written to {path}")
    print()
    return 0 if report["ok"] else 1


def run_uae_scan(args) -> int:
    from .core.uae_data_guard import scan_tree
    report = scan_tree(pathlib.Path.cwd())
    print(f"\n  {report['summary']} ({report.get('files_scanned', 0)} files scanned)")
    for f in report["findings"]:
        print(f"  {f['file']}:{f['line']}  {f['kind'].replace('_', ' ')} {f['masked']}  ({f['severity']}) {f['hint']}")
    if report["findings"]:
        print(f"\n  {report['law']}")
    print()
    return 0 if report["ok"] else 1


def run_standup(args) -> int:
    from .core.speech_standup import build_standup
    report = build_standup(pathlib.Path.cwd(), since_hours=args.hours)
    print()
    for s in report["speakers"]:
        print(f"  \033[1m{s['agent']}\033[0m ({s['role']}, ~{s['seconds']}s): {s['script']}")
    print()
    return 0


def run_testdata(args) -> int:
    from .core import synthetic_data
    root = pathlib.Path.cwd()
    try:
        schema = (root / args.schema).read_text(encoding="utf-8")
        out = synthetic_data.write(root, schema, rows=max(1, min(args.rows, synthetic_data.MAX_ROWS)), seed=args.seed, fuzz=args.fuzz)
    except (OSError, ValueError) as e:
        print(f"\n  {e}\n")
        return 1
    print("\n  " + ", ".join(f"{t}: {n} rows" for t, n in out["rows"].items()))
    for f in out["files"]:
        print(f"  wrote {f}")
    print()
    return 0


def run_swarm(args: argparse.Namespace) -> int:
    """Several DevSquads on one project. The shared board lives on the project's git server ("origin")."""
    claims = Claims(pathlib.Path.cwd())
    try:
        top = claims.refs.git("rev-parse", "--show-toplevel")
        if top.returncode != 0:
            raise ClaimError("This folder isn't a git project. Sharing work needs one.")
        root = pathlib.Path(top.stdout.strip())
        if claims.refs.git("remote", "get-url", "origin").returncode != 0:
            raise ClaimError("This project has no shared git server called 'origin', so there is nobody to share with yet.")
        if args.swarm_command == "next" and not 5 <= args.minutes <= 240:
            raise ClaimError("--minutes has to be between 5 and 240.")
        team = Team(root, Claims(root, lease=getattr(args, "minutes", 30) * 60.0))
        if args.swarm_command == "add":
            card = team.add(args.title, args.file, args.test_file, args.body)
            print(f"\n\033[1;32m✓ On the shared board:\033[0m {card['id']}\n  Changes {card['file']} and {card['test_file']}\n")
            return 0
        if args.swarm_command == "done":
            team.done(args.card, args.force)
            print(f"\n\033[1;32m✓ {args.card} is done.\033[0m Its files are free again.\n")
            return 0
        if args.swarm_command == "status":
            return _swarm_status(team, args.json)
        provider = get_provider(provider_type=args.provider, model=args.model)
        if isinstance(provider, TemplateProvider) or not provider.is_available():
            raise ClaimError(f"No card was taken. {provider.note}" if getattr(provider, "note", "") else "No AI model is running on this computer, so no card was taken. Start Ollama, or name another one with --provider.")
        return 0 if team.work(lambda folder, card: _swarm_run(folder, card, provider), lambda card, task, plan: _swarm_agree(task, plan, args.yes), lambda text: print(f"  {text}")) else 1
    except ClaimError as e:
        return fail(str(e))
    except KeyboardInterrupt:
        return fail("Stopped. Nothing was pushed, and the card is free again.", code=130)
    except Exception as e:
        return fail(f"The run failed, and the card is free again: {e}")


def _swarm_run(root: pathlib.Path, card: dict, provider):
    relay = AutonomousRelay(provider=provider, root=root, event_callback=lambda agent, event, data: print(f"  [{agent}] {data.get('message', event)}"))
    return relay.run_task(goal=card["title"] + (f"\n\n{card['body']}" if card["body"] else ""), target_file=card["file"], test_file=card["test_file"])


def _swarm_agree(task, plan: dict, yes: bool) -> bool:
    print(f"\n  {(task.tdd or {}).get('verdict', '')}")
    for d in task.diffs:
        print(f"\n  \033[1m{d.file_path}\033[0m (+{d.additions} -{d.deletions})")
        for line in (d.patch_text or "").splitlines()[:40]:
            print(f"     {line}")
    if yes:
        return True
    then = " and open a pull request" if plan["can_open_pr"] else ""
    try:
        return input(f"\n  Push this to {plan['remote']} as {plan['branch']}{then}? [y/N] ").strip().lower() in ("y", "yes")
    except EOFError:                                        # nobody is there to answer
        return False


def _swarm_status(team: Team, as_json: bool = False) -> int:
    cards = team.cards()
    if as_json:
        print(json.dumps([{k: v for k, v in c.items() if not k.startswith("_")} for c in cards], indent=2))
        return 0
    if not cards:
        print("\n  The shared board is empty. Add a card: devsquad swarm add \"What you want\" --file path/to/file.py\n")
        return 0
    print()
    for c in cards:
        say = {"free": "free", "working": f"{c.get('holder')} is working on it{when(c.get('until'))}", "damaged": "held by an entry on the git server that is damaged. `devsquad swarm done` clears it with this card", "review": f"waiting for review: {c.get('holder')} pushed {c.get('branch')}",
               "waiting": f"waits for {c.get('holder_card')}, which changes the same file", "stuck": f"needs a person: {c['tries']} tries weren't proven", "unreadable": "can't be read, so nobody will take it"}[c["state"]]
        print(f"  \033[1m{c['id']}\033[0m  {c['title']}\n    {c.get('file', '')}  [{say}]" + (f"\n    Last time: {c['note']}" if c["note"] else ""))
    print()
    return 0


def main(args: Optional[List[str]] = None) -> int:
    parser = build_parser()
    parsed = parser.parse_args(args)

    if parsed.command == "init":
        return run_init()
    elif parsed.command == "task":
        return run_task(parsed)
    elif parsed.command == "up":
        return run_up(parsed)
    elif parsed.command == "review":
        return run_review(parsed)
    elif parsed.command == "apply":
        return run_apply(parsed)
    elif parsed.command == "rollback":
        return run_rollback(parsed)
    elif parsed.command == "fix":
        return run_fix(parsed)
    elif parsed.command == "contracts":
        return run_contracts(parsed)
    elif parsed.command == "workspace":
        return run_workspace(parsed)
    elif parsed.command == "guard":
        return run_guard(parsed)
    elif parsed.command == "deps":
        return run_deps(parsed)
    elif parsed.command == "uae-scan":
        return run_uae_scan(parsed)
    elif parsed.command == "swarm":
        return run_swarm(parsed)
    elif parsed.command == "standup":
        return run_standup(parsed)
    elif parsed.command == "testdata":
        return run_testdata(parsed)
    return 0


if __name__ == "__main__":
    sys.exit(main())
