"""Which version of ClearView is running: a short commit id for the page footer.

Read once per process from the checkout's .git folder (Streamlit Community Cloud deploys a git clone), with
`CLEARVIEW_BUILD` as an override for hosts that ship without .git. No network, no subprocess on the page path.
"""
from __future__ import annotations

import os
import re
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SHA = re.compile(r"^[0-9a-f]{40}$")


def _git_dir(root: Path) -> Path | None:
    dot = root / ".git"
    if dot.is_dir():
        return dot
    if dot.is_file():   # a worktree or submodule: "gitdir: <path>"
        line = dot.read_text(encoding="utf-8").strip()
        if line.startswith("gitdir:"):
            path = Path(line[7:].strip())
            return path if path.is_absolute() else (root / path).resolve()
    return None


def commit(root: Path = ROOT) -> str | None:
    """The full commit id the checkout is on, or None."""
    try:
        git = _git_dir(root)
        if git is None:
            return None
        head = (git / "HEAD").read_text(encoding="utf-8").strip()
        if SHA.match(head):           # detached HEAD
            return head
        if not head.startswith("ref:"):
            return None
        ref = head[4:].strip()
        common = git
        if (git / "commondir").is_file():
            common = (git / (git / "commondir").read_text(encoding="utf-8").strip()).resolve()
        for base in (git, common):
            loose = base / ref
            if loose.is_file():
                value = loose.read_text(encoding="utf-8").strip()
                return value if SHA.match(value) else None
        packed = common / "packed-refs"
        if packed.is_file():
            for line in packed.read_text(encoding="utf-8").splitlines():
                parts = line.split()
                if len(parts) == 2 and parts[1] == ref and SHA.match(parts[0]):
                    return parts[0]
    except (OSError, UnicodeDecodeError):
        return None
    return None


@lru_cache(maxsize=1)
def tag() -> str:
    """"build 1a2b3c4" — or the CLEARVIEW_BUILD value, or "build local" when neither is known."""
    override = re.sub(r"[^0-9A-Za-z._-]", "", os.environ.get("CLEARVIEW_BUILD", ""))[:40]
    if override:
        return f"build {override}"
    full = commit()
    return f"build {full[:7]}" if full else "build local"
