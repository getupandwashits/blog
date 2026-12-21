"""Unit tests for blog privacy gate and one-way public sync scripts."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest

BLOG_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BLOG_ROOT / "scripts"))

import check_privacy  # noqa: E402
import sync_public  # noqa: E402


class CheckPrivacyTests(unittest.TestCase):
    def _write(self, root: Path, rel: str, content: str) -> Path:
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def test_clean_repo_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._write(
                root,
                "src/content/posts/clean.md",
                (
                    "---\n"
                    'title: "Paged KV Cache Notes"\n'
                    'description: "Summary of paged KV memory layout."\n'
                    "pubDate: 2026-12-21\n"
                    "---\n\n"
                    "Regular technical content with https://github.com/vllm-project/vllm.\n"
                ),
            )
            self._write(root, "public/favicon.svg", "<svg></svg>\n")
            self._write(root, "public/_headers", "/*\n  X-Content-Type-Options: nosniff\n")
            self.assertEqual(check_privacy.scan(root), [])

    def test_scans_cloudflare_headers_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._write(root, "public/_headers", "# /home/alice/secret\n")
            violations = check_privacy.scan(root)
            self.assertTrue(any("_headers" in v for v in violations))

    def test_detects_local_paths_across_os(self) -> None:
        samples = [
            "path = /home/alice/dev/repo",
            "path = /Users/alice/Documents/notes.md",
            "path = /mnt/c/Users/alice/secret.txt",
            "path = /root/.ssh/config",
            r"path = C:\Users\alice\Desktop\cv.pdf",
            "path = D:/Projects/private/app.py",
            "path = ~/dev/projects/foo",
            "link = file:///tmp/report.html",
        ]
        for sample in samples:
            with self.subTest(sample=sample):
                hits = check_privacy.scan_text_lines(sample, "src/test.md")
                self.assertTrue(hits, f"expected violation for {sample!r}")

    def test_detects_private_tokens_case_insensitive_and_cjk_without_boundaries(self) -> None:
        samples = [
            "Check t3-thread://v2/abc123",
            "Check T3-THREAD://v2/abc123",
            "See foamvault notes",
            "See JOB_SEARCH tracker",
            "打开我的证件与证明文件夹",
            "https://AtomGit.com/org/private",
            "token ghp_1234567890abcdef1234",
            "token sk-abcdefghijklmnopqrstuvwx",
            "token hf_abcdefghijklmnopqrstuvwx",
            "-----BEGIN OPENSSH PRIVATE KEY-----",
            "contact 13812345678",
        ]
        for sample in samples:
            with self.subTest(sample=sample):
                hits = check_privacy.scan_text_lines(sample, "src/test.md")
                self.assertTrue(hits, f"expected violation for {sample!r}")

    def test_detects_symlinks_in_public_dirs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "outside.txt"
            target.write_text("hello", encoding="utf-8")
            (root / "src").mkdir(parents=True)
            (root / "src" / "linked.md").symlink_to(target)

            violations = check_privacy.scan(root)
            self.assertTrue(any("[symlink]" in v for v in violations))

    def test_frontmatter_validation_blocks_todo_in_published_but_allows_in_draft(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._write(
                root,
                "src/content/posts/draft-post.md",
                (
                    "---\n"
                    'title: "Draft Title"\n'
                    'description: "TODO: add a concise public summary before publishing."\n'
                    "pubDate: 2026-12-21\n"
                    "draft: true\n"
                    "---\n\nBody.\n"
                ),
            )
            self.assertEqual(check_privacy.scan(root), [])

            self._write(
                root,
                "src/content/posts/published-todo.md",
                (
                    "---\n"
                    'title: "Published Title"\n'
                    'description: "TODO: finish description"\n'
                    "pubDate: 2026-12-21\n"
                    "draft: false\n"
                    "---\n\nBody.\n"
                ),
            )
            violations = check_privacy.scan(root)
            self.assertTrue(any("placeholder marker" in v for v in violations))

    def test_frontmatter_validation_catches_missing_or_bad_date(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._write(
                root,
                "src/content/posts/bad-date.md",
                "---\ntitle: \"X\"\ndescription: \"Desc\"\npubDate: not-a-date\n---\n\nBody.\n",
            )
            violations = check_privacy.scan(root)
            self.assertTrue(any("invalid pubDate" in v for v in violations))


class SyncPublicTests(unittest.TestCase):
    def test_sync_prs_filters_private_fields_and_sorts_merged_first(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            prs_dir = root / "prs"
            (prs_dir / "pr-merged").mkdir(parents=True)
            (prs_dir / "pr-merged" / "pr.toml").write_text(
                (
                    'repo = "vllm-project/vllm"\n'
                    'status = "MERGED"\n'
                    'title = "Merged perf fix"\n'
                    "pr_number = 101\n"
                    'pr_url = "https://github.com/vllm-project/vllm/pull/101"\n'
                    'updated_at = "2026-12-18"\n'
                    'owner_thread = "t3-thread://v2/secret"\n'
                    'read_only_ref = "/home/user/private.patch"\n'
                ),
                encoding="utf-8",
            )
            (prs_dir / "pr-open").mkdir(parents=True)
            (prs_dir / "pr-open" / "pr.toml").write_text(
                (
                    'repo = "vllm-project/vllm-omni"\n'
                    'status = "SUBMITTED"\n'
                    'title = "Open PR"\n'
                    "pr_number = 202\n"
                    'pr_url = "https://github.com/vllm-project/vllm-omni/pull/202"\n'
                    "updated_at = 2026-12-20\n"
                ),
                encoding="utf-8",
            )
            (prs_dir / "pr-draft").mkdir(parents=True)
            (prs_dir / "pr-draft" / "pr.toml").write_text(
                (
                    'repo = "vllm-project/vllm"\n'
                    'status = "DRAFT"\n'
                    'title = "Should be ignored"\n'
                    "pr_number = 303\n"
                    'pr_url = "https://github.com/vllm-project/vllm/pull/303"\n'
                ),
                encoding="utf-8",
            )
            (prs_dir / "pr-atomgit").mkdir(parents=True)
            (prs_dir / "pr-atomgit" / "pr.toml").write_text(
                (
                    'repo = "private/repo"\n'
                    'status = "MERGED"\n'
                    'title = "Private mirror"\n'
                    "pr_number = 404\n"
                    'pr_url = "https://atomgit.com/private/repo/pull/404"\n'
                ),
                encoding="utf-8",
            )
            (prs_dir / "pr-corrupt").mkdir(parents=True)
            (prs_dir / "pr-corrupt" / "pr.toml").write_text("broken = [toml", encoding="utf-8")

            out_path = root / "opensource.json"
            rc = sync_public.sync_prs(prs_dir, out_path)
            self.assertEqual(rc, 0)

            payload = json.loads(out_path.read_text(encoding="utf-8"))
            self.assertEqual(len(payload["prs"]), 2)
            self.assertEqual(payload["prs"][0]["status"], "MERGED")
            self.assertEqual(payload["prs"][0]["number"], 101)
            self.assertEqual(payload["prs"][1]["status"], "SUBMITTED")
            self.assertEqual(payload["prs"][1]["updated_at"], "2026-12-20")
            raw_json = out_path.read_text(encoding="utf-8")
            self.assertNotIn("t3-thread://", raw_json)
            self.assertNotIn("/home/", raw_json)
            self.assertNotIn("atomgit", raw_json)

    def test_import_post_draft_handles_crlf_frontmatter_and_escaping(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "note.md"
            src.write_bytes(
                (
                    "---\r\n"
                    "# comment should not become title\r\n"
                    'title: old "quoted" \\\\ title\r\n'
                    "---\r\n\r\n"
                    "# Heading In Body\r\n\r\n"
                    "Paragraph content.\r\n"
                ).encode("utf-8")
            )
            posts_dir = root / "posts"
            rc = sync_public.import_post_draft(src, "my-test-post", None, posts_dir=posts_dir)
            self.assertEqual(rc, 0)

            dst = posts_dir / "my-test-post.md"
            text = dst.read_text(encoding="utf-8")
            self.assertIn("draft: true", text)
            self.assertNotIn("# comment should not become title", text)
            self.assertIn("# Heading In Body", text)
            fm = check_privacy.parse_frontmatter(text)
            self.assertIsNotNone(fm)
            assert fm is not None
            self.assertEqual(fm["draft"], "true")

            # Refuses overwrite
            rc_dup = sync_public.import_post_draft(src, "my-test-post", None, posts_dir=posts_dir)
            self.assertEqual(rc_dup, 1)

    def test_import_post_draft_finds_h1_after_intro_text(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "note.md"
            src.write_text("\n\n# Real Heading Title\n\nBody text.\n", encoding="utf-8")
            posts_dir = root / "posts"
            rc = sync_public.import_post_draft(src, "intro-heading", None, posts_dir=posts_dir)
            self.assertEqual(rc, 0)
            text = (posts_dir / "intro-heading.md").read_text(encoding="utf-8")
            self.assertIn('title: "Real Heading Title"', text)

    def test_sync_benchmarks_converts_comparison_json_safely(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            comp = root / "comparison.json"
            comp.write_text(
                json.dumps(
                    {
                        "baseline_label": "llama.cpp",
                        "env_audit": {
                            "fair": True,
                            "verified": True,
                            "warnings_by_engine": {"eng": ["local hostname /home/alice/secret"]},
                        },
                        "engines": [
                            {
                                "label": "custom-engine",
                                "model": "Qwen-35B",
                                "quant": "EXL3",
                                "spec_mode": "dflash2",
                                "timestamp_utc": "2026-12-21T04:22:20Z",
                                "mean_prefill_tok_s": 8410.41,
                                "prefill_speedup_vs_baseline": 4.315,
                                "mean_decode_tok_s": 234.289,
                                "decode_speedup_vs_baseline": 2.811,
                                "max_aggregate_tok_s": 422.502,
                                "mean_tok_per_s_per_w": 1.6477,
                                "peak_vram_gib": 14.299,
                                "peak_rss_gib": 4.122,
                                "zero_swap_passed": True,
                                "overall_pass_rate_pct": 70.0,
                                "cold_start_s": 9.018,
                                "decode_coverage": {"partial": False},
                                "prefill_coverage": {"partial": False},
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            out = root / "benchmarks.json"
            rc = sync_public.sync_benchmarks(
                comp,
                out,
                hardware="RTX 5060 Ti 16 GB",
                bench_title="Test Snapshot",
            )
            self.assertEqual(rc, 0)
            data = json.loads(out.read_text(encoding="utf-8"))
            self.assertFalse(data["is_placeholder"])
            self.assertTrue(data["fairness_verified"])
            self.assertEqual(data["updated_at"], "2026-12-21")
            self.assertEqual(data["entries"][0]["decode_tps"], 234.3)
            self.assertEqual(data["entries"][0]["vram_gib"], 14.3)
            self.assertNotIn("/home/", out.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
