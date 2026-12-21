# 项目约束（`blog`）

AI Infra 个人技术博客（Astro 静态站，单向聚合 infer-learning / infer-bench / vllm-upstream-prs 公开展示面）。

## 核心边界

- 编码前先将上游/高质量参考实现放入 `refs/`（已忽略，不入库）并对齐接口与基准。
- 改动通过本地测试/门禁后，仅暂存本次改动创建清晰 commit。
