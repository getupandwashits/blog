#!/usr/bin/env python3
"""Read-only public exporter for the personal blog.

One-way pull only: never mutates upstream source repositories.
  1) --prs: pull public MERGED / SUBMITTED PRs from ~/dev/projects/vllm-upstream-prs
            into src/data/opensource.json (strictly public fields only).
  2) --post <src.md> --slug <slug>: copy a local Markdown note into
            src/content/posts/<slug>.md with draft: true for manual review.
  3) --bench <comparison.json>: convert an infer-bench comparison.json export
            into src/data/benchmarks.json (strictly public numeric metrics only).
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


def _as_float(value: object, digits: int = 3) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return round(float(value), digits)
    return None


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


def sync_benchmarks(
    comparison_path: Path,
    out_path: Path,
    hardware: str,
    bench_title: str,
) -> int:
    if not comparison_path.is_file():
        print(f"[sync_public] ERROR: comparison JSON not found: {comparison_path}", file=sys.stderr)
        return 1

    try:
        raw = json.loads(comparison_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"[sync_public] ERROR: failed to read {comparison_path}: {exc}", file=sys.stderr)
        return 1

    engines = raw.get("engines")
    if not isinstance(engines, list) or not engines:
        print("[sync_public] ERROR: comparison JSON contains no 'engines' list", file=sys.stderr)
        return 1

    env_audit = raw.get("env_audit") if isinstance(raw.get("env_audit"), dict) else {}
    fairness_verified: bool | None = None
    if isinstance(env_audit.get("verified"), bool) and isinstance(env_audit.get("fair"), bool):
        fairness_verified = bool(env_audit["verified"] and env_audit["fair"])

    entries: list[dict[str, object]] = []
    latest_date = ""
    for item in engines:
        if not isinstance(item, dict):
            continue
        ts = str(item.get("timestamp_utc", "")).strip()
        if len(ts) >= 10 and ts[:10] > latest_date:
            latest_date = ts[:10]

        decode_cov = item.get("decode_coverage") if isinstance(item.get("decode_coverage"), dict) else {}
        prefill_cov = item.get("prefill_coverage") if isinstance(item.get("prefill_coverage"), dict) else {}
        partial = bool(decode_cov.get("partial") or prefill_cov.get("partial"))

        notes_parts: list[str] = []
        cold_start = _as_float(item.get("cold_start_s"), 2)
        if cold_start is not None:
            notes_parts.append(f"cold start {cold_start:.2f}s")
        tok_w = _as_float(item.get("mean_tok_per_s_per_w"), 2)
        if tok_w is not None:
            notes_parts.append(f"{tok_w:.2f} tok/s/W")
        if partial:
            notes_parts.append("partial workload coverage")

        entries.append(
            {
                "engine": str(item.get("label") or item.get("name") or "unknown").strip(),
                "model": str(item.get("model") or "unknown").strip(),
                "quant": str(item.get("quant") or "").strip(),
                "spec_mode": str(item.get("spec_mode") or "off").strip(),
                "prefill_tps": _as_float(item.get("mean_prefill_tok_s"), 1),
                "prefill_speedup": _as_float(item.get("prefill_speedup_vs_baseline"), 2),
                "decode_tps": _as_float(item.get("mean_decode_tok_s"), 1),
                "decode_speedup": _as_float(item.get("decode_speedup_vs_baseline"), 2),
                "aggregate_tps": _as_float(item.get("max_aggregate_tok_s"), 1),
                "tok_per_s_per_w": tok_w,
                "vram_gib": _as_float(item.get("peak_vram_gib"), 2),
                "rss_gib": _as_float(item.get("peak_rss_gib"), 2),
                "zero_swap_passed": (
                    item.get("zero_swap_passed") if isinstance(item.get("zero_swap_passed"), bool) else None
                ),
                "pass_rate_pct": _as_float(item.get("overall_pass_rate_pct"), 1),
                "partial_coverage": partial,
                "notes": " · ".join(notes_parts),
            }
        )

    payload = {
        "title": bench_title,
        "hardware": hardware,
        "updated_at": latest_date or date.today().isoformat(),
        "is_placeholder": False,
        "baseline_label": str(raw["baseline_label"]).strip() if raw.get("baseline_label") else None,
        "fairness_verified": fairness_verified,
        "entries": entries,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"[sync_public] OK: exported {len(entries)} benchmark engine(s) -> {out_path}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="One-way public data exporter for the blog")
    parser.add_argument("--prs", action="store_true", help="Sync public PRs from vllm-upstream-prs")
    parser.add_argument("--prs-dir", type=Path, default=DEFAULT_PRS_DIR, help="Path to vllm-upstream-prs/prs")
    parser.add_argument("--post", type=Path, help="Import a local markdown note as a draft post")
    parser.add_argument("--slug", help="Output slug for --post (e.g. inferd-kv-offload)")
    parser.add_argument("--title", help="Optional title override for --post")
    parser.add_argument("--bench", type=Path, help="Import an infer-bench comparison.json snapshot")
    parser.add_argument(
        "--hardware",
        default="RTX 5060 Ti 16 GB (sm_120) · 30 GiB Host RAM",
        help="Public hardware summary label for --bench",
    )
    parser.add_argument(
        "--bench-title",
        default="Single-GPU Local LLM Inference Snapshot",
        help="Public snapshot title for --bench",
    )
    args = parser.parse_args(argv)

    if not args.prs and not args.post and not args.bench:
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
    if args.bench:
        rc = sync_benchmarks(
            args.bench,
            BLOG_ROOT / "src/data/benchmarks.json",
            hardware=args.hardware,
            bench_title=args.bench_title,
        )
        if rc != 0:
            return rc
    return 0


if __name__ == "__main__":
    sys.exit(main())
