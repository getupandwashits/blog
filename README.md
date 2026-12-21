# `blog` — AI Infra 个人技术博客

基于 **Astro 5** 的极简静态技术博客，作为 AI Infra 推理框架方向的公开展示面，单向只读聚合本地 `infer-learning`（精选脱敏文章）、`infer-bench`（实测数据快照）与 `vllm-upstream-prs`（公开 PR 贡献墙）。

## 目录结构

| 路径 | 用途 |
| :--- | :--- |
| `src/content/posts/` | Markdown 技术文章（`draft: true` 不发布，支持 Shiki 代码高亮与 KaTeX 公式） |
| `src/data/opensource.json` | 上游公开 PR 快照（由 `npm run sync:prs` 从 `vllm-upstream-prs` 单向生成） |
| `src/data/benchmarks.json` | 推理基准公开快照（由 `infer-bench` 实测导出后更新） |
| `scripts/sync_public.py` | 本地单向只读导出脚本（拉取公开 PR / 导入文章草稿） |
| `scripts/check_privacy.py` | 发布前隐私与内部路径泄露扫描门禁 |
| `.github/workflows/deploy.yml` | GitHub Pages 自动部署（Cloudflare Pages 零配置通用） |

## 常用命令

```bash
# 本地开发预览（http://localhost:4321）
npm run dev

# 从本机 vllm-upstream-prs 单向刷新公开 PR 列表
npm run sync:prs

# 从本地笔记导入一篇待审草稿（默认 draft: true，人工脱敏后再发布）
python3 scripts/sync_public.py --post /path/to/note.md --slug my-post-slug

# 从 infer-bench comparison.json 单向导入公开基准快照
python3 scripts/sync_public.py --bench /path/to/comparison.json

# 发布前门禁（脚本单测 + 隐私扫描 + Astro 类型检查 + 静态构建）
npm run gate
```

## 部署（二选一，仓库代码通用）

1. **Cloudflare Pages（推荐）**：已预置 `.node-version`（Node 22）、`public/_headers`（安全头与 `/_astro/*` 长期缓存）、`wrangler.jsonc` 及 `CF_PAGES_URL` 自动识别。
   - **Git 集成部署**：在 Cloudflare Dashboard 关联 GitHub 仓库 → Build command 填 `npm run gate`，Build output directory 填 `dist`（绑定自定义域名后在环境变量设 `SITE_URL=https://your.domain`）。
   - **CLI 直传部署**：执行 `npm run gate && npx wrangler pages deploy dist`。
2. **GitHub Pages**：将本仓推送为 `getupandwashits/getupandwashits.github.io`（或项目页仓库并设 Repository Variable `SITE_BASE=/blog`），在仓库 `Settings -> Pages` 将 Source 改为 `GitHub Actions`，推送 `main` 自动上线。
