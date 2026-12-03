#!/usr/bin/env python3
"""Fail-closed Traffic Light Protocol (TLP 2.0) pre-commit gate.

Default policy:
- Workorders (WO-*, wo-*, *_COMPLETION_REPORT*, *workorder*) default to TLP:AMBER.
- Public repositories: block TLP:AMBER, TLP:AMBER+STRICT, TLP:YELLOW (alias), and TLP:RED.
  Keep TLP:AMBER workorders in a private repository or -local/ (gitignored).
- Private repositories: allow TLP:AMBER; block TLP:RED (must never leave -local/).
- Unknown/unconfigured repository visibility fails closed as "public".

Zero third-party dependencies. Compatible with Windows and Linux.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Iterable, List, Optional, Tuple

DEFAULT_WORKORDER_TLP = "TLP:AMBER"

# Normalize FIRST TLP 2.0 tags (+ accept YELLOW as an alias for AMBER)
TLP_ORDER = {
    "TLP:CLEAR": 0,
    "TLP:GREEN": 1,
    "TLP:AMBER": 2,
    "TLP:AMBER+STRICT": 3,
    "TLP:RED": 4,
}

# Filenames that default to TLP:AMBER when no explicit TLP header is present.
WORKORDER_NAME_RE = re.compile(
    r"(?:^wo[-_]|workorder|_completion_report\b)",
    re.IGNORECASE,
)

# Explicit classification declarations in header/frontmatter/JSON.
# Intentionally anchored to declaration keys so prose or code mentioning TLP
# constants does not false-positive.
HEADER_DECL_RE = re.compile(
    r"(?:"
    r"\*{0,2}classification\*{0,2}\s*:"
    r"|^\s*tlp\s*:"
    r"|\"tlp\"\s*:"
    r"|\"classification\"\s*:"
    r")",
    re.IGNORECASE,
)

TLP_TOKEN_RE = re.compile(
    r"\bTLP\s*:\s*(CLEAR|GREEN|AMBER\+STRICT|AMBER|YELLOW|RED)\b",
    re.IGNORECASE,
)

JSON_TLP_VALUE_RE = re.compile(
    r"\"tlp\"\s*:\s*\"(?:TLP\s*:\s*)?(CLEAR|GREEN|AMBER\+STRICT|AMBER|YELLOW|RED)\"",
    re.IGNORECASE,
)

YAML_TLP_VALUE_RE = re.compile(
    r"^\s*tlp\s*:\s*['\"]?(?:TLP\s*:\s*)?(CLEAR|GREEN|AMBER\+STRICT|AMBER|YELLOW|RED)['\"]?\s*$",
    re.IGNORECASE,
)


def normalize_tlp(raw: str) -> str:
    token = raw.strip().upper().replace(" ", "")
    if not token.startswith("TLP:"):
        token = f"TLP:{token}"
    if token == "TLP:YELLOW":
        return "TLP:AMBER"
    return token


def is_workorder_path(rel_path: str) -> bool:
    norm = rel_path.replace("\\", "/")
    parts = [p for p in norm.split("/") if p]
    if not parts:
        return False
    basename = parts[-1]
    if "workorders" in [p.lower() for p in parts[:-1]]:
        return True
    return bool(WORKORDER_NAME_RE.search(basename))


def detect_explicit_tlp(rel_path: str, text: str) -> Optional[str]:
    """Return explicit TLP tag declared in JSON or top-40 header lines, if any."""
    # Check JSON first for .json files
    if rel_path.lower().endswith(".json"):
        try:
            obj = json.loads(text)
            if isinstance(obj, dict):
                val = obj.get("tlp")
                if isinstance(val, str) and val.strip():
                    m = re.match(
                        r"^(?:TLP\s*:\s*)?(CLEAR|GREEN|AMBER\+STRICT|AMBER|YELLOW|RED)$",
                        val.strip(),
                        re.IGNORECASE,
                    )
                    if m:
                        return normalize_tlp(m.group(1))
        except Exception:
            pass
        m = JSON_TLP_VALUE_RE.search(text[:4096])
        if m:
            return normalize_tlp(m.group(1))
        return None

    # Inspect first 40 lines for header/frontmatter declarations
    lines = text.splitlines()[:40]
    found: List[str] = []
    for line in lines:
        ym = YAML_TLP_VALUE_RE.match(line)
        if ym:
            found.append(normalize_tlp(ym.group(1)))
            continue
        if HEADER_DECL_RE.search(line):
            for tm in TLP_TOKEN_RE.finditer(line):
                found.append(normalize_tlp(tm.group(1)))
    if not found:
        return None
    # Return highest sensitivity declared in header
    return max(found, key=lambda t: TLP_ORDER.get(t, 2))


def evaluate_file(
    rel_path: str,
    text: Optional[str],
    visibility: str,
) -> Optional[Tuple[str, str, str]]:
    """Return (rel_path, effective_tlp, reason) if blocked, else None."""
    explicit = detect_explicit_tlp(rel_path, text) if text is not None else None
    wo = is_workorder_path(rel_path)

    if explicit is not None:
        effective = explicit
        source = f"explicit header ({explicit})"
    elif wo:
        effective = DEFAULT_WORKORDER_TLP
        source = f"workorder default ({DEFAULT_WORKORDER_TLP})"
    else:
        return None

    vis = visibility.strip().lower()
    if vis == "public":
        if TLP_ORDER.get(effective, 2) >= TLP_ORDER["TLP:AMBER"]:
            return (
                rel_path,
                effective,
                f"blocked in public repo [{source}] — keep in private repo or -local/",
            )
    elif vis == "private":
        if TLP_ORDER.get(effective, 2) >= TLP_ORDER["TLP:RED"]:
            return (
                rel_path,
                effective,
                f"blocked in private repo [{source}] — TLP:RED must never leave -local/",
            )
    else:
        # Unknown visibility fails closed as public
        if TLP_ORDER.get(effective, 2) >= TLP_ORDER["TLP:AMBER"]:
            return (
                rel_path,
                effective,
                f"blocked (unknown visibility '{visibility}' fails closed as public) [{source}]",
            )
    return None


def load_repo_visibility(repo_root: Path, override: Optional[str]) -> str:
    if override:
        return override.strip().lower()
    policy_file = repo_root / ".tlp-policy.json"
    if policy_file.is_file():
        try:
            data = json.loads(policy_file.read_text(encoding="utf-8"))
            vis = str(data.get("repo_visibility", "")).strip().lower()
            if vis in ("public", "private"):
                return vis
        except Exception:
            pass
    # Fail closed as public when policy is absent or unreadable
    return "public"


def git_repo_root() -> Path:
    out = subprocess.check_output(
        ["git", "rev-parse", "--show-toplevel"],
        stderr=subprocess.DEVNULL,
        text=True,
    ).strip()
    return Path(out)


def staged_files(repo_root: Path) -> List[str]:
    out = subprocess.check_output(
        ["git", "-C", str(repo_root), "diff", "--cached", "--name-only", "--diff-filter=ACM"],
        text=True,
    )
    return [line.strip() for line in out.splitlines() if line.strip()]


def read_staged_text(repo_root: Path, rel_path: str) -> Optional[str]:
    try:
        raw = subprocess.check_output(
            ["git", "-C", str(repo_root), "show", f":{rel_path}"],
            stderr=subprocess.DEVNULL,
        )
    except subprocess.CalledProcessError:
        return None
    if b"\x00" in raw[:8192]:
        return None
    return raw.decode("utf-8", errors="ignore")


def scan_paths(
    paths: Iterable[str],
    visibility: str,
    reader,
) -> List[Tuple[str, str, str]]:
    violations: List[Tuple[str, str, str]] = []
    for rel_path in paths:
        text = reader(rel_path)
        res = evaluate_file(rel_path, text, visibility)
        if res is not None:
            violations.append(res)
    return violations


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Fail-closed TLP pre-commit gate")
    parser.add_argument("--staged", action="store_true", help="Scan git staged blobs")
    parser.add_argument("--files", nargs="*", help="Explicit file paths to scan")
    parser.add_argument(
        "--visibility",
        choices=["public", "private"],
        default=None,
        help="Override repo visibility (otherwise read from .tlp-policy.json; fails closed as public)",
    )
    parser.add_argument("--repo-root", default=None, help="Repository root path")
    parser.add_argument("--quiet", action="store_true", help="Suppress OK output")
    args = parser.parse_args(argv)

    repo_root = Path(args.repo_root) if args.repo_root else git_repo_root()
    visibility = load_repo_visibility(repo_root, args.visibility)

    if args.staged:
        paths = staged_files(repo_root)
        violations = scan_paths(paths, visibility, lambda p: read_staged_text(repo_root, p))
    elif args.files:
        def _disk_reader(p: str) -> Optional[str]:
            fp = Path(p) if os.path.isabs(p) else repo_root / p
            if not fp.is_file():
                return None
            raw = fp.read_bytes()
            if b"\x00" in raw[:8192]:
                return None
            return raw.decode("utf-8", errors="ignore")

        violations = scan_paths(args.files, visibility, _disk_reader)
    else:
        parser.error("Specify --staged or --files")
        return 2

    if violations:
        print(f"TLP GATE REFUSED (repo_visibility={visibility}):", file=sys.stderr)
        for path, tlp, reason in violations:
            print(f"  - {path} [{tlp}]: {reason}", file=sys.stderr)
        return 1

    if not args.quiet:
        print(f"TLP GATE PASS (repo_visibility={visibility})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
