#!/usr/bin/env python3
"""Pre-publish privacy, symlink, and frontmatter gate for the blog repository.

Scans src/ and public/ to ensure no local absolute paths, private workspaces,
internal thread links, secret-like tokens, symlinks, or unfinished published
frontmatter leak into public site artifacts.
"""

from __future__ import annotations

import argparse
from pathlib import Path
import re
import sys

BLOG_ROOT = Path(__file__).resolve().parent.parent
SCAN_DIR_NAMES = ("src", "public")
SCAN_FILENAMES = frozenset({"_headers", "_redirects"})
SCAN_EXTS = frozenset(
    {
        ".md",
        ".mdx",
        ".astro",
        ".ts",
        ".mts",
        ".js",
        ".mjs",
        ".cjs",
        ".jsx",
        ".tsx",
        ".json",
        ".css",
        ".html",
        ".txt",
        ".xml",
        ".svg",
        ".yaml",
        ".yml",
        ".toml",
        ".csv",
    }
)

FORBIDDEN_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("local Linux home path", re.compile(r"/home/[a-zA-Z0-9._-]+/")),
    ("local Linux root/WSL path", re.compile(r"(?<![a-zA-Z0-9._-])/(?:root|mnt/[a-z])/[a-zA-Z0-9._-]+")),
    ("local macOS home path", re.compile(r"/Users/[a-zA-Z0-9._-]+/")),
    (
        "local Windows path",
        re.compile(r"(?i)(?<![a-zA-Z0-9])[A-Z]:(?:\\|/)(?:Users|Windows|Program Files|dev|Projects|Work)(?:\\|/)"),
    ),
    ("local tilde dev path", re.compile(r"~/dev/")),
    ("local file:// URI", re.compile(r"(?i)file:///")),
    ("internal T3 thread link", re.compile(r"(?i)t3-thread://")),
    ("private workspace token", re.compile(r"(?i)\b(FoamVault|job_search|ascend-compute-pool)\b")),
    ("private CJK workspace token", re.compile(r"证件与证明")),
    ("private AtomGit URL", re.compile(r"(?i)atomgit\.(?:com|net)")),
    ("PEM private key header", re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH )?PRIVATE KEY-----")),
    (
        "API key / token prefix",
        re.compile(
            r"\b(?:ghp_|gho_|ghu_|ghs_|ghr_|github_pat_)[A-Za-z0-9_]{16,}\b"
            r"|\b(?:sk-[A-Za-z0-9_-]{20,}|hf_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}"
            r"|AIza[0-9A-Za-z_-]{35}|xox[baprs]-[A-Za-z0-9-]{10,})\b"
        ),
    ),
    ("China mobile number", re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")),
)

ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}(?:[T\s]\d{2}:\d{2}(?::\d{2})?(?:Z|[+-]\d{2}:\d{2})?)?$")
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME)\b", re.IGNORECASE)


def _strip_yaml_quotes(value: str) -> str:
    val = value.strip()
    if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
        return val[1:-1].strip()
    return val


def parse_frontmatter(text: str) -> dict[str, str] | None:
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    if not normalized.startswith("---\n"):
        return None
    end_match = re.search(r"\n---[ \t]*(?:\n|$)", normalized[4:])
    if not end_match:
        return None
    block = normalized[4 : 4 + end_match.start()]
    fields: dict[str, str] = {}
    for line in block.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or ":" not in line:
            continue
        if line[0].isspace():
            continue
        key, raw_val = line.split(":", 1)
        fields[key.strip()] = _strip_yaml_quotes(raw_val)
    return fields


def scan_text_lines(text: str, rel: str | Path) -> list[str]:
    violations: list[str] = []
    for lineno, line in enumerate(text.splitlines(), start=1):
        for label, pattern in FORBIDDEN_PATTERNS:
            if pattern.search(line):
                violations.append(f"{rel}:{lineno}: [{label}] {line.strip()[:120]}")
    return violations


def validate_post_frontmatter(path: Path, text: str, rel: str | Path) -> list[str]:
    violations: list[str] = []
    fm = parse_frontmatter(text)
    if fm is None:
        return [f"{rel}:1: [frontmatter] missing or unterminated YAML frontmatter"]

    for req in ("title", "description", "pubDate"):
        if not fm.get(req):
            violations.append(f"{rel}:1: [frontmatter] missing required field '{req}'")

    pub_date = fm.get("pubDate", "")
    if pub_date and not ISO_DATE_RE.match(pub_date):
        violations.append(f"{rel}:1: [frontmatter] invalid pubDate format: {pub_date!r} (expected YYYY-MM-DD)")

    is_draft = fm.get("draft", "false").lower() == "true"
    if not is_draft:
        for field_name in ("title", "description"):
            val = fm.get(field_name, "")
            if PLACEHOLDER_RE.search(val):
                violations.append(
                    f"{rel}:1: [frontmatter] published post contains placeholder marker in '{field_name}': {val[:80]}"
                )
    return violations


def scan(root: Path = BLOG_ROOT) -> list[str]:
    violations: list[str] = []
    posts_dir = root / "src" / "content" / "posts"

    for dirname in SCAN_DIR_NAMES:
        base = root / dirname
        if not base.exists():
            continue
        if base.is_symlink():
            violations.append(f"{dirname}: [symlink] symlinks are forbidden in public site directories")
            continue
        for path in sorted(base.rglob("*")):
            rel = path.relative_to(root)
            if path.is_symlink():
                violations.append(f"{rel}: [symlink] symlinks are forbidden in public site directories")
                continue
            if not path.is_file() or (
                path.suffix.lower() not in SCAN_EXTS and path.name not in SCAN_FILENAMES
            ):
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            violations.extend(scan_text_lines(text, rel))

            if path.suffix.lower() in {".md", ".mdx"} and posts_dir in path.parents:
                violations.extend(validate_post_frontmatter(path, text, rel))

    return violations


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Pre-publish privacy and frontmatter gate")
    parser.add_argument("--root", type=Path, default=BLOG_ROOT, help="Blog repository root to scan")
    args = parser.parse_args(argv)

    violations = scan(args.root)
    if violations:
        print("[check_privacy] FAILED — potential private/internal leak or invalid frontmatter:", file=sys.stderr)
        for item in violations:
            print(f"  - {item}", file=sys.stderr)
        return 1
    print("[check_privacy] OK: no private paths, internal links, symlinks, secrets, or invalid frontmatter found.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
