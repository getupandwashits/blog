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
from datetime import date
import json
from pathlib import Path
import re
import sys
import tomllib

BLOG_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PRS_DIR = Path.home() / "dev/projects/vllm-upstream-prs/prs"
PUBLIC_STATUSES = frozenset({"MERGED", "SUBMITTED"})
PUBLIC_URL_RE = re.compile(r"^https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/pull/\d+$")


def sync_prs(prs_dir: Path, out_path: Path) -> int:
    if not prs_dir.is_dir():
        print(f"[sync_public] ERROR: PRs directory not found: {prs_dir}", file=sys.stderr)
        return 1

    records: list[dict[str, object]] = []
    for toml_path in sorted(prs_dir.glob("*/pr.toml")):
        data = tomllib.loads(toml_path.read_text(encoding="utf-8"))
        status = str(data.get("status", "")).upper()
        pr_url = str(data.get("pr_url", "")).strip()
        if status not in PUBLIC_STATUSES or not PUBLIC_URL_RE.match(pr_url):
            continue
        records.append(
            {
                "repo": str(data.get("repo", "")).strip(),
                "number": int(data.get("pr_number", 0)),
                "title": str(data.get("title", "")).strip(),
                "status": status,
                "url": pr_url,
                "updated_at": str(data.get("updated_at", "")).strip(),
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


def import_post_draft(src: Path, slug: str, title: str | None) -> int:
    if not src.is_file():
        print(f"[sync_public] ERROR: source markdown not found: {src}", file=sys.stderr)
        return 1
    if not re.match(r"^[a-z0-9][a-z0-9-]{0,80}$", slug):
        print(f"[sync_public] ERROR: invalid slug (lowercase alphanumeric + hyphen): {slug!r}", file=sys.stderr)
        return 1

    raw = src.read_text(encoding="utf-8").lstrip()
    inferred_title = title
    if not inferred_title:
        m = re.match(r"^#\s+(.+)$", raw, flags=re.MULTILINE)
        inferred_title = m.group(1).strip() if m else src.stem

    body = raw
    if body.startswith("---\n"):
        # Preserve existing frontmatter body only; strip old frontmatter cleanly.
        end = body.find("\n---\n", 4)
        if end != -1:
            body = body[end + 5 :].lstrip()

    frontmatter = (
        "---\n"
        f'title: "{inferred_title.replace(chr(34), chr(39))}"\n'
        'description: "TODO: add a concise public summary before publishing."\n'
        f"pubDate: {date.today().isoformat()}\n"
        'tags: ["ai-infra"]\n'
        "draft: true\n"
        "---\n\n"
    )
    dst = BLOG_ROOT / "src/content/posts" / f"{slug}.md"
    if dst.exists():
        print(f"[sync_public] ERROR: target post already exists: {dst}", file=sys.stderr)
        return 1

    dst.write_text(frontmatter + body, encoding="utf-8")
    print(f"[sync_public] OK: created draft {dst} (review, sanitize, then set draft: false)")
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

    rc = 0
    if args.prs:
        rc = sync_prs(args.prs_dir, BLOG_ROOT / "src/data/opensource.json")
        if rc != 0:
            return rc
    if args.post:
        if not args.slug:
            print("[sync_public] ERROR: --slug is required with --post", file=sys.stderr)
            return 1
        rc = import_post_draft(args.post, args.slug, args.title)
    return rc


if __name__ == "__main__":
    sys.exit(main())
