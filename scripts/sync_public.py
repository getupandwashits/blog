#!/usr/bin/env python3
"""Read-only public exporter for the personal blog.

One-way pull only: never mutates upstream source repositories.
  1) --prs: pull public MERGED / SUBMITTED PRs from ~/dev/projects/vllm-upstream-prs
            into src/data/opensource.json (strictly public fields only).
  2) --post <src.md> --slug <slug>: copy a local Markdown note into
            src/content/posts/<slug>.md with draft: true for manual review.
"""

from __future__ import annotations

import argparse
from datetime import date, datetime
import json
from pathlib import Path
import re
import sys
import tomllib

SCRIPT_DIR = Path(__file__).resolve().parent
BLOG_ROOT = SCRIPT_DIR.parent
DEFAULT_PRS_DIR = Path.home() / "dev/projects/vllm-upstream-prs/prs"
PUBLIC_STATUSES = frozenset({"MERGED", "SUBMITTED"})
PUBLIC_URL_RE = re.compile(r"^https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/pull/\d+$")
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,80}$")

if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))
import check_privacy  # noqa: E402


def _normalize_date(value: object) -> str:
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return str(value or "").strip()


def sync_prs(prs_dir: Path, out_path: Path) -> int:
    if not prs_dir.is_dir():
        print(f"[sync_public] ERROR: PRs directory not found: {prs_dir}", file=sys.stderr)
        return 1

    records: list[dict[str, object]] = []
    for toml_path in sorted(prs_dir.glob("*/pr.toml")):
        try:
            data = tomllib.loads(toml_path.read_text(encoding="utf-8"))
        except (OSError, tomllib.TOMLDecodeError) as exc:
            print(f"[sync_public] WARN: skipping unreadable TOML {toml_path.name}: {exc}", file=sys.stderr)
            continue

        status = str(data.get("status", "")).strip().upper()
        pr_url = str(data.get("pr_url", "")).strip()
        repo = str(data.get("repo", "")).strip()
        title = str(data.get("title", "")).strip()
        if status not in PUBLIC_STATUSES or not PUBLIC_URL_RE.match(pr_url) or not repo or not title:
            continue

        raw_number = data.get("pr_number")
        try:
            number = int(raw_number) if raw_number is not None else 0
        except (TypeError, ValueError):
            number = 0
        if number <= 0:
            match = re.search(r"/pull/(\d+)$", pr_url)
            number = int(match.group(1)) if match else 0
        if number <= 0:
            continue

        records.append(
            {
                "repo": repo,
                "number": number,
                "title": title,
                "status": status,
                "url": pr_url,
                "updated_at": _normalize_date(data.get("updated_at", "")),
            }
        )

    # Sort MERGED first, then active; within each group sort by updated_at desc then number desc.
    merged = sorted(
        [r for r in records if r["status"] == "MERGED"],
        key=lambda r: (str(r["updated_at"]), int(r["number"])),
        reverse=True,
    )
    active = sorted(
        [r for r in records if r["status"] != "MERGED"],
        key=lambda r: (str(r["updated_at"]), int(r["number"])),
        reverse=True,
    )

    payload = {
        "synced_at": date.today().isoformat(),
        "prs": [*merged, *active],
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"[sync_public] OK: wrote {len(payload['prs'])} public PRs -> {out_path}")
    return 0


def _strip_existing_frontmatter(text: str) -> tuple[dict[str, str], str]:
    normalized = text.replace("\r\n", "\n").replace("\r", "\n").lstrip("\ufeff")
    stripped = normalized.lstrip()
    if not stripped.startswith("---\n"):
        return {}, stripped
    end_match = re.search(r"\n---[ \t]*(?:\n|$)", stripped[4:])
    if not end_match:
        return {}, stripped
    fm = check_privacy.parse_frontmatter(stripped) or {}
    body = stripped[4 + end_match.end() :].lstrip()
    return fm, body


def import_post_draft(
    src: Path,
    slug: str,
    title: str | None,
    posts_dir: Path | None = None,
) -> int:
    if not src.is_file():
        print(f"[sync_public] ERROR: source markdown not found: {src}", file=sys.stderr)
        return 1
    if not SLUG_RE.match(slug):
        print(f"[sync_public] ERROR: invalid slug (lowercase alphanumeric + hyphen): {slug!r}", file=sys.stderr)
        return 1

    raw = src.read_text(encoding="utf-8")
    existing_fm, body = _strip_existing_frontmatter(raw)

    inferred_title = title
    if not inferred_title:
        inferred_title = existing_fm.get("title") or None
    if not inferred_title:
        heading_match = re.search(r"^#\s+(.+)$", body, flags=re.MULTILINE)
        inferred_title = heading_match.group(1).strip() if heading_match else src.stem

    frontmatter = (
        "---\n"
        f"title: {json.dumps(inferred_title, ensure_ascii=False)}\n"
        'description: "TODO: add a concise public summary before publishing."\n'
        f"pubDate: {date.today().isoformat()}\n"
        'tags: ["ai-infra"]\n'
        "draft: true\n"
        "---\n\n"
    )

    target_dir = posts_dir or (BLOG_ROOT / "src/content/posts")
    target_dir.mkdir(parents=True, exist_ok=True)
    dst = target_dir / f"{slug}.md"
    if dst.exists():
        print(f"[sync_public] ERROR: target post already exists: {dst}", file=sys.stderr)
        return 1

    content = frontmatter + body
    dst.write_text(content, encoding="utf-8")
    print(f"[sync_public] OK: created draft {dst} (review, sanitize, then set draft: false)")

    leaks = check_privacy.scan_text_lines(content, dst.name)
    if leaks:
        print(
            f"[sync_public] NOTICE: {len(leaks)} privacy-gate item(s) detected in draft — redact before committing:",
            file=sys.stderr,
        )
        for item in leaks[:5]:
            print(f"  - {item}", file=sys.stderr)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="One-way public data exporter for the blog")
    parser.add_argument("--prs", action="store_true", help="Sync public PRs from vllm-upstream-prs")
    parser.add_argument("--prs-dir", type=Path, default=DEFAULT_PRS_DIR, help="Path to vllm-upstream-prs/prs")
    parser.add_argument("--post", type=Path, help="Import a local markdown note as a draft post")
    parser.add_argument("--slug", help="Output slug for --post (e.g. inferd-kv-offload)")
    parser.add_argument("--title", help="Optional title override for --post")
    args = parser.parse_args(argv)

    if not args.prs and not args.post:
        parser.print_help()
        return 1

    if args.prs:
        rc = sync_prs(args.prs_dir, BLOG_ROOT / "src/data/opensource.json")
        if rc != 0:
            return rc
    if args.post:
        if not args.slug:
            print("[sync_public] ERROR: --slug is required with --post", file=sys.stderr)
            return 1
        rc = import_post_draft(args.post, args.slug, args.title)
        if rc != 0:
            return rc
    return 0


if __name__ == "__main__":
    sys.exit(main())
