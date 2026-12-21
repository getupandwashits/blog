#!/usr/bin/env python3
"""Pre-publish privacy and internal-leak gate for the blog repository.

Scans src/ and public/ to ensure no local absolute paths, private workspaces,
internal thread links, or secret-like strings leak into public site artifacts.
"""

from __future__ import annotations

from pathlib import Path
import re
import sys

BLOG_ROOT = Path(__file__).resolve().parent.parent
SCAN_DIRS = (BLOG_ROOT / "src", BLOG_ROOT / "public")
SCAN_EXTS = frozenset({".md", ".mdx", ".astro", ".ts", ".js", ".json", ".css", ".html", ".txt", ".xml"})

FORBIDDEN_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("local Linux home path", re.compile(r"/home/[a-zA-Z0-9._-]+/")),
    ("local macOS home path", re.compile(r"/Users/[a-zA-Z0-9._-]+/")),
    ("internal T3 thread link", re.compile(r"t3-thread://")),
    ("private workspace token", re.compile(r"\b(FoamVault|job_search|证件与证明|ascend-compute-pool)\b")),
    ("private AtomGit URL", re.compile(r"atomgit\.com")),
    ("private key / token prefix", re.compile(r"\b(ghp_|gho_|github_pat_|sk-[A-Za-z0-9]{20,})\b")),
    ("China mobile number", re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")),
)


def scan() -> list[str]:
    violations: list[str] = []
    for base in SCAN_DIRS:
        if not base.is_dir():
            continue
        for path in sorted(base.rglob("*")):
            if not path.is_file() or path.suffix.lower() not in SCAN_EXTS:
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            rel = path.relative_to(BLOG_ROOT)
            for lineno, line in enumerate(text.splitlines(), start=1):
                for label, pattern in FORBIDDEN_PATTERNS:
                    if pattern.search(line):
                        violations.append(f"{rel}:{lineno}: [{label}] {line.strip()[:120]}")
    return violations


def main() -> int:
    violations = scan()
    if violations:
        print("[check_privacy] FAILED — potential private/internal leak detected:", file=sys.stderr)
        for item in violations:
            print(f"  - {item}", file=sys.stderr)
        return 1
    print("[check_privacy] OK: no private paths, internal links, or secret patterns found.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
