# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""Notification hub: tells Slack, Discord, Telegram or your desktop when something needs you.

Events: a run is staged for review, a review is approved and applied, or a run's tests broke.
Nothing is sent until you add a channel, and you choose which events each install sends.

Webhook addresses are secrets (anyone holding one can post to your channel), so they live in
.devsquad/notifications.json with owner-only permissions, are never sent back to the browser in
full, and never appear in the history log. Only https addresses are accepted, apart from
localhost, which is useful for testing.
"""

import json
import os
import pathlib
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable, Dict, List, Optional

EVENTS = {
    "task_staged": "A run is staged for review",
    "review_approved": "A reviewed change was applied",
    "ci_broken": "A run's tests failed",
}
CHANNELS = ("slack", "discord", "telegram", "desktop")
TELEGRAM_TOKEN = re.compile(r"^\d{5,}:[A-Za-z0-9_-]{20,}$")


def mask_url(url: str) -> str:
    p = urllib.parse.urlsplit(url or "")
    tail = (p.path + ("?" + p.query if p.query else ""))[-4:]
    return f"{p.scheme}://{p.netloc}/…{tail}" if p.netloc else ""


def _check_url(url: str, channel: str) -> str:
    url = (url or "").strip()
    p = urllib.parse.urlsplit(url)
    local = p.hostname in ("127.0.0.1", "localhost", "::1")
    if p.scheme not in ("https", "http") or not p.hostname or (p.scheme == "http" and not local):
        raise ValueError(f"The {channel} webhook must be an https:// address.")
    return url


def payload_for(channel: str, title: str, body: str, chat_id: str = "") -> Dict[str, Any]:
    if channel == "slack":
        return {"text": f"*{title}*\n{body}".strip()}
    if channel == "discord":
        return {"content": f"**{title}**\n{body}".strip()[:1990]}
    if channel == "telegram":
        return {"chat_id": chat_id, "text": f"{title}\n{body}".strip()[:4000]}
    raise ValueError(f"Unknown channel: {channel}")


def _clean(text: str, limit: int = 200) -> str:
    """Text for a desktop notification: quotes and backslashes removed so they can't break the script."""
    return re.sub(r"[\"\\`$]", "", str(text)).replace("\n", " ")[:limit]


def _desktop_command(title: str, body: str) -> Optional[List[str]]:
    t, b = _clean(title, 80), _clean(body)
    if sys.platform == "darwin":
        return ["osascript", "-e", f'display notification "{b}" with title "{t}"']
    if sys.platform.startswith("linux"):
        return ["notify-send", t, b]
    return None


def _run_desktop(cmd: List[str]) -> None:
    subprocess.run(cmd, capture_output=True, timeout=5, check=True)


class Notifier:
    def __init__(self, root: pathlib.Path, desktop_runner: Optional[Callable[[List[str]], Any]] = None, timeout: float = 5.0):
        self.root = pathlib.Path(root)
        self.path = self.root / ".devsquad" / "notifications.json"
        self.history_path = self.root / ".devsquad" / "notifications" / "history.jsonl"
        self.desktop_runner = desktop_runner or _run_desktop
        self.timeout = timeout

    def config(self) -> Dict[str, Any]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def configured(self) -> bool:
        c = self.config()
        return bool(c.get("slack") or c.get("discord") or c.get("telegram_token") or c.get("desktop"))

    def save(self, changes: Dict[str, Any]) -> Dict[str, Any]:
        cfg = self.config()
        for ch in ("slack", "discord"):
            if ch in changes:
                cfg[ch] = _check_url(changes[ch], ch) if changes[ch] else ""
        if "telegram_token" in changes:
            token = str(changes["telegram_token"] or "").strip()
            if token and not TELEGRAM_TOKEN.match(token):
                raise ValueError("That doesn't look like a Telegram bot token (it looks like 123456:ABC…).")
            cfg["telegram_token"] = token
        if "telegram_chat_id" in changes:
            chat = str(changes["telegram_chat_id"] or "").strip()
            if chat and not re.fullmatch(r"-?\d{1,20}|@\w{5,32}", chat):
                raise ValueError("The Telegram chat ID is a number (or @channelname).")
            cfg["telegram_chat_id"] = chat
        if "desktop" in changes:
            cfg["desktop"] = bool(changes["desktop"])
        if "events" in changes:
            events = [e for e in (changes["events"] or []) if e in EVENTS]
            cfg["events"] = events
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._keep_out_of_git()
        self.path.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
        try:
            os.chmod(self.path, 0o600)
        except OSError:
            pass
        return self.public_config()

    def _keep_out_of_git(self) -> None:
        """Webhook URLs and bot tokens are secrets: .devsquad/.gitignore lists the file before it is written."""
        ignore = self.path.parent / ".gitignore"
        try:
            lines = ignore.read_text(encoding="utf-8").splitlines() if ignore.is_file() else []
            if self.path.name not in lines:
                ignore.write_text("\n".join(lines + [self.path.name]) + "\n", encoding="utf-8")
        except OSError:
            pass

    def public_config(self) -> Dict[str, Any]:
        c = self.config()
        token = c.get("telegram_token", "")
        return {"slack": mask_url(c.get("slack", "")), "discord": mask_url(c.get("discord", "")),
                "telegram": bool(token and c.get("telegram_chat_id")),
                "telegram_token": ("…" + token[-4:]) if token else "", "telegram_chat_id": c.get("telegram_chat_id", ""),
                "desktop": bool(c.get("desktop")), "events": c.get("events", list(EVENTS))}

    def _post(self, url: str, payload: Dict[str, Any]) -> None:
        req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), method="POST",
                                     headers={"Content-Type": "application/json", "User-Agent": "DevSquad-Notifier"})
        with urllib.request.urlopen(req, timeout=self.timeout) as r:
            if r.status >= 300:
                raise RuntimeError(f"HTTP {r.status}")

    def send(self, event: str, title: str, body: str = "", force: bool = False) -> List[Dict[str, Any]]:
        """Sends to every channel set up for `event` (all channels when `force`). Never raises."""
        cfg = self.config()
        if not force and event not in cfg.get("events", list(EVENTS)):
            return []
        targets = []
        for ch in ("slack", "discord"):
            if cfg.get(ch):
                targets.append((ch, lambda ch=ch: self._post(cfg[ch], payload_for(ch, title, body))))
        if cfg.get("telegram_token") and cfg.get("telegram_chat_id"):
            url = f"https://api.telegram.org/bot{cfg['telegram_token']}/sendMessage"
            targets.append(("telegram", lambda: self._post(url, payload_for("telegram", title, body, cfg["telegram_chat_id"]))))
        if cfg.get("desktop"):
            def desktop():
                cmd = _desktop_command(title, body)
                if not cmd:
                    raise RuntimeError("desktop notifications aren't supported on this system")
                self.desktop_runner(cmd)
            targets.append(("desktop", desktop))
        results = []
        for channel, fn in targets:
            try:
                fn()
                results.append({"channel": channel, "ok": True})
            except (OSError, urllib.error.URLError, RuntimeError, ValueError, subprocess.SubprocessError) as e:
                msg = str(getattr(e, "reason", e)) or e.__class__.__name__
                results.append({"channel": channel, "ok": False, "error": msg.replace(cfg.get("telegram_token") or "\0", "…")})
        self._record(event, title, results)
        return results

    def _record(self, event: str, title: str, results: List[Dict[str, Any]]) -> None:
        if not results:
            return
        self.history_path.parent.mkdir(parents=True, exist_ok=True)
        with self.history_path.open("a", encoding="utf-8") as f:
            for r in results:
                f.write(json.dumps({"ts": time.time(), "event": event, "title": title[:200], **r}) + "\n")

    def history(self, limit: int = 50) -> List[Dict[str, Any]]:
        try:
            lines = self.history_path.read_text(encoding="utf-8").splitlines()
        except OSError:
            return []
        out = []
        for line in lines[-limit:]:
            try:
                out.append(json.loads(line))
            except ValueError:
                continue
        return out


def notify_event(root: pathlib.Path, event: str, title: str, body: str = "") -> None:
    """Fire-and-forget: sends in the background so a slow webhook never holds up the agents."""
    n = Notifier(root)
    if not n.path.is_file() or not n.configured():
        return
    threading.Thread(target=n.send, args=(event, title, body), daemon=True).start()
