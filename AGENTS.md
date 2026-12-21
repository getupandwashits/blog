# 项目约束（`blog`）

AI Infra 个人技术博客（Layer 2 独立静态站工程仓，脚本随代码走，完全自治）。

## 核心边界

- **单向只读消费，严禁反向写回**：仅可只读读取 `infer-learning`、`infer-bench`、`vllm-upstream-prs` 的公开数据快照；严禁修改上游仓，严禁挂载跨仓软链。
- **公网脱敏红线**：发布/提交前必须运行 `npm run gate`（`scripts/check_privacy.py` + `astro check && astro build`），禁止泄露本地绝对路径、私密仓（`job_search` / `FoamVault` / `证件与证明`）、未定榜竞赛细节、内部 `t3-thread://` 链接或 AtomGit 信息。
- **文章人工审校上线**：通过 `scripts/sync_public.py --post` 导入的内容默认 `draft: true`，须经人工脱敏与质量核验后改为 `draft: false` 再提交推送。
- **改动通过本地门禁后自动本地 commit**（禁擅自 `git push`）。
