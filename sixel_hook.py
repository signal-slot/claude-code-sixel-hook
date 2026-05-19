#!/usr/bin/env python3
"""PostToolUse hook: auto-render image content from tool results via libsixel.

Reads the Claude Code PostToolUse JSON on stdin, walks ``tool_response`` for
image blocks, converts each one with ``img2sixel``, then:

* Inside tmux: spawns a temporary ``split-window`` pane that displays the
  sixel image. Previous image pane (if still alive) is killed first so only
  the latest image stays visible.
* Outside tmux: writes raw sixel to the user's controlling tty as a best
  effort (Claude Code's TUI usually overdraws it, so tmux is recommended).
"""
from __future__ import annotations

import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile
from typing import Iterator

MAX_BYTES = 16 * 1024 * 1024
MAX_WIDTH = "800"
IMG2SIXEL_TIMEOUT = 15
PANE_ID_FILE = "/tmp/claude-sixel-pane-id"
SPLIT_SIZE = "55%"


def find_images(obj: object) -> Iterator[tuple[str, str]]:
    """Yield (mimeType, base64_data) for every image-bearing dict.

    Handles three shapes seen in Claude Code tool responses:
      - MCP ImageContent:   {"type": "image", "data": <b64>, "mimeType": <mime>}
      - Read tool response: {"type": "image", "file": {"base64": <b64>, "type": <mime>, ...}}
      - Anthropic API block: {"type": "image", "source": {"type": "base64", "media_type": <mime>, "data": <b64>}}
    """
    if isinstance(obj, dict):
        if obj.get("type") == "image":
            if isinstance(obj.get("data"), str):
                yield obj.get("mimeType") or "image/png", obj["data"]
            file_obj = obj.get("file")
            if isinstance(file_obj, dict) and isinstance(file_obj.get("base64"), str):
                yield file_obj.get("type") or "image/png", file_obj["base64"]
            src = obj.get("source")
            if isinstance(src, dict) and src.get("type") == "base64" and isinstance(src.get("data"), str):
                yield src.get("media_type") or "image/png", src["data"]
        for v in obj.values():
            yield from find_images(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from find_images(v)


def to_sixel(img_bytes: bytes) -> bytes | None:
    try:
        res = subprocess.run(
            ["img2sixel", "-w", MAX_WIDTH],
            input=img_bytes,
            capture_output=True,
            timeout=IMG2SIXEL_TIMEOUT,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return None
    if res.returncode != 0:
        return None
    return res.stdout


def kill_previous_pane() -> None:
    try:
        with open(PANE_ID_FILE) as f:
            old_id = f.read().strip()
    except OSError:
        return
    if not old_id:
        return
    try:
        subprocess.run(
            ["tmux", "kill-pane", "-t", old_id],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=2,
        )
    except Exception:
        pass


def display_via_tmux_split(sixel_bytes: bytes, title: str = "image") -> bool:
    kill_previous_pane()
    try:
        fd, path = tempfile.mkstemp(prefix="claude-sixel-", suffix=".six")
        with os.fdopen(fd, "wb") as f:
            f.write(sixel_bytes)
    except OSError:
        return False
    cmd = (
        f"cat {path}; rm -f {path}; "
        f"printf '\\n[any key to close]'; "
        f"stty -echo -icanon min 1; dd bs=1 count=1 2>/dev/null >/dev/null"
    )
    try:
        res = subprocess.run(
            ["tmux", "split-window", "-h", "-l", SPLIT_SIZE,
             "-P", "-F", "#{pane_id}",
             "-e", f"CLAUDE_IMAGE_TITLE={title}",
             cmd],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=5,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return False
    except Exception:
        return False
    if res.returncode != 0:
        return False
    pane_id = res.stdout.decode().strip()
    try:
        with open(PANE_ID_FILE, "w") as f:
            f.write(pane_id)
    except OSError:
        pass
    return True


def open_user_tty():
    try:
        return open("/dev/tty", "wb", buffering=0)
    except OSError:
        pass
    seen = set()
    pid = os.getppid()
    for _ in range(32):
        if pid <= 1 or pid in seen:
            break
        seen.add(pid)
        for fd in (0, 1, 2):
            try:
                target = os.readlink(f"/proc/{pid}/fd/{fd}")
            except OSError:
                continue
            if target.startswith("/dev/pts/") or target.startswith("/dev/tty"):
                try:
                    return open(target, "wb", buffering=0)
                except OSError:
                    continue
        try:
            with open(f"/proc/{pid}/stat") as f:
                fields = f.read().split()
            pid = int(fields[3])
        except (OSError, ValueError, IndexError):
            break
    return None


def write_to_tty(sixel: bytes) -> bool:
    tty = open_user_tty()
    if tty is None:
        return False
    try:
        tty.write(b"\n")
        tty.write(sixel)
        tty.write(b"\n")
        return True
    except Exception:
        return False


def main() -> int:
    if not shutil.which("img2sixel"):
        return 0
    try:
        payload = json.load(sys.stdin)
    except Exception:
        return 0

    response = payload.get("tool_response") or payload.get("toolResponse") or {}
    images = list(find_images(response))
    if not images:
        return 0

    tool = payload.get("tool_name") or payload.get("toolName")
    in_tmux = bool(os.environ.get("TMUX"))

    for idx, (_mime, data) in enumerate(images):
        try:
            raw = base64.b64decode(data, validate=False)
        except Exception:
            continue
        if not raw or len(raw) > MAX_BYTES:
            continue
        sixel = to_sixel(raw)
        if not sixel:
            continue
        title = f"{tool or 'image'} [{idx + 1}/{len(images)}]"
        if in_tmux:
            display_via_tmux_split(sixel, title)
        else:
            write_to_tty(sixel)

    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        sys.exit(0)
