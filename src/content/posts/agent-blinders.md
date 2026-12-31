---
title: "开源 agent-blinders（蒙眼布）：按角色隔离上下文的多 Agent 协作框架"
description: "开源多 Agent 长程研发协作框架 agent-blinders（蒙眼布）：按角色隔离上下文，结合去锚定对抗调研、跨家族冷审与 git worktree 并行工作子线。"
pubDate: 2026-12-31
tags: ["multi-agent", "ai-agent", "t3-code", "open-source"]
draft: false
---

开源了日常打比赛和做优化时打磨的多 Agent 框架 agent-blinders（蒙眼布），给折腾长程 RSI 的朋友做个参考：

高复杂度长程任务里，单靠 goal 模式「许愿」效果并不好：单 Agent 容易陷入局部最优、跨轮遗忘、并发受限，还天然倾向堆功能和写防御性代码，跑久了仓库越来越臃肿。核心思路是按角色隔离上下文、刻意少看无关历史：通过去锚定对抗调研子线、跨家族冷审与强约束多工作子线（git worktree 隔离防撞）稳定高并发推进，实验成败按代码版本自动记台账，同时支持跨主线协同；换代后做对抗调研，并在冷上下文里清理旧债、给代码瘦身，沉淀单主题 ADR，高价值源码与论文/规范存进本地参考池。

![agent-blinders 架构全景图](../../assets/posts/agent-blinders/architecture-zh.svg)

框架尽量极简可配置，目前深度基于 T3 Code 原生能力构建。欢迎试用体验，觉得有启发顺手点个 Star，期待一起提 Issue / PR 打磨！

- GitHub：https://github.com/getupandwashits/agent-blinders
- GitCode：https://gitcode.com/getupandwashits/agent-blinders
