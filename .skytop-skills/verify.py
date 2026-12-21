#!/usr/bin/env python3
"""Self-contained check (stdlib only) that a project's registry-installed skills are intact.

Copied by phase 4 into each project as .skytop-skills/verify.py and run by the project's CI:
* every row of .skytop-skills.lock.json points at <.claude|.agents>/skills/<name>;
* the folder exists, has no symlinks, and its tree hash equals the audited sha256;
* the row records a passed, non-skipped NVIDIA audit and a pinned 40-hex revision.
Local edits to a managed skill fail here on purpose: customise by copying the skill under a new
name (never edited in place), or upgrade through skytop-agent-skills (install_skills.py upgrade).

  python3 .skytop-skills/verify.py [PROJECT_ROOT]     # exit 0 ok / 1 problems
"""
import hashlib
import json
import pathlib
import re
import sys

DIRS = (".claude/skills", ".agents/skills")
NAME = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")


def tree_hash(folder: pathlib.Path) -> str:
    h = hashlib.sha256()
    for p in sorted(folder.rglob("*")):
        if p.is_symlink():
            raise ValueError(f"symlink {p}")
        if p.is_file():
            h.update(p.relative_to(folder).as_posix().encode() + b"\0")
            h.update(hashlib.sha256(p.read_bytes()).digest())
    return h.hexdigest()


def main(argv) -> int:
    root = pathlib.Path(argv[1] if len(argv) > 1 else ".").resolve()
    lock_path = root / ".skytop-skills.lock.json"
    if not lock_path.is_file() or lock_path.is_symlink():
        print("no registry lock file: nothing to verify")
        return 0
    lock = json.loads(lock_path.read_text())
    problems = []
    for row in lock.get("installed", []):
        dest = str(row.get("dest", ""))
        head, _, name = dest.rpartition("/")
        if head not in DIRS or not NAME.match(name):
            problems.append(f"invalid dest {dest!r}")
            continue
        folder = root / dest
        audit = row.get("audit") or {}
        if not re.fullmatch(r"[0-9a-f]{40}", str(row.get("revision", ""))):
            problems.append(f"{dest}: revision not pinned")
        if not audit.get("passed") or audit.get("skipped"):
            problems.append(f"{dest}: no passed NVIDIA audit recorded")
        if any(p.is_symlink() for p in (root / head.split("/")[0], root / head, folder)):
            problems.append(f"{dest}: symlink in path")
            continue
        if not folder.is_dir():
            problems.append(f"{dest}: missing")
            continue
        try:
            got = tree_hash(folder)
        except ValueError as exc:
            problems.append(f"{dest}: {exc}")
            continue
        if got != row.get("sha256"):
            problems.append(f"{dest}: modified (sha256 {got[:12]} != audited {str(row.get('sha256'))[:12]})")
    for p in problems:
        print("FAIL", p)
    print(f"{len(lock.get('installed', []))} managed skill folder(s): " + ("ok" if not problems else f"{len(problems)} problem(s)"))
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
