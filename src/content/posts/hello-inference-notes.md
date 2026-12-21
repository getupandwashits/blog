---
title: "Hello, Inference Notes：为什么搭这个博客"
description: "把 AI Infra 源码精读、本地单卡推理基准与开源 PR 贡献放到同一个长期可维护的展示面。"
pubDate: 2026-12-21
tags: ["meta", "ai-infra"]
---

这个站点用来记录我在 **AI Infra 与大模型推理系统** 方向的工程笔记、实测数据和开源贡献。

## 为什么不只写纯文字笔记？

写推理框架时，单看概念总结往往缺少抓手，真正有信息密度的东西通常由三部分组成：

1. **机制拆解与踩坑录（Posts）**：从 Paged KV Cache、Radix Prefix Reuse、Continuous Batching 到低比特量化，记录真实写引擎与调优过程中碰到的边界问题与根因。
2. **可复现的实测数据（Benchmarks）**：所有结论尽量落回统一评测条件下的 Prefill/Decode 吞吐、P99 延迟与显存占用，拒绝无基线的“体感优化”。
3. **上游开源贡献（Open Source）**：在 `vLLM`、`vLLM-Ascend`、`vLLM-Omni`、`SGLang` 等框架里提的 Bugfix 与性能优化 PR，是最直接的工程检验。

接下来这里会陆续整理和更新这些内容，保持克制、简洁、可复现。
