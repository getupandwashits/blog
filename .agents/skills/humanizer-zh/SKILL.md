---
name: humanizer-zh
description: >-
  Use when writing, rewriting, or polishing Chinese blog posts, technical reports,
  documentation, or summaries to strip AI slop, bureaucratic phrasing, internal
  engineering jargon (such as 门禁/收口/闭环), and formulaic structures while
  keeping facts, numbers, certainty levels, and technical accuracy intact.
---

# Humanizer-zh（中文博客与技术报告去 AI 味）

基于 [`op7418/humanizer-zh`](https://github.com/op7418/humanizer-zh)（融合 `blader/humanizer v3.0.0`、`Humanizer-zh PR 39` 与 `hardikpandya/stop-slop`），并针对中文技术博客与技术报告补充了去内部黑话与客观精简规则。完整 31 条中文表达检查模式与示例见 [references/patterns-zh.md](./references/patterns-zh.md)。

## 优先级约束（发生冲突时按顺序执行）

1. **事实与确定程度第一**：不凭空新增数据、日期、来源、经历或实现细节；不丢失原文独立信息；不把“可能/计划/仅在某条件下”改写成“确定/已经/全面”。
2. **尊重体裁与编辑范围**：
   - 技术博客 / 技术报告：客观、理性、精简，直接给要点和数据，不做多余铺垫，不强行口语化卖萌，也不写公文/通稿腔。
   - 仅润色已有文稿时，不擅自改写核心观点或扩写新论据；保护代码块、行内代码、命令、路径、URL、表格数据与 YAML frontmatter 原样不变。
3. **写人话，去内部黑话与模板套话**：面向公网读者的文章，把内部研发/CI 黑话翻译成正常技术表述，删掉没有信息量的起跑句和总结套话。

## 高频雷区（写完必扫）

| 雷区类型 | 典型 AI / 官话写法 | 改写方向 |
|---|---|---|
| 公文起手式 | `本报告记录……`、`本文将深入探讨……`、`实测结论：……`、`核心目标是……` | 直接陈述做了什么、结论是什么，删掉预告句 |
| 内部流程黑话 | `门禁`、`收口`、`打通工程闭环`、`第一约束`、`帕累托领先` | 换成读者一眼懂的话：`要求`、`硬条件`、`限制`、`测试标准`、`唯一满足……的方案` |
| 宣传与拔高词 | `全面领先`、`显著提升`、`彻底解决`、`极致`、`统治力`、`反哺`、`赋能`、`无缝` | 直接写数字或具体效果，删掉虚词 |
| 假对比与强凑三段式 | `不是 X，而是 Y`、`稳定可靠、快速响应、易于维护` | 两边都有信息才保留对比；合并同义堆叠 |
| 过度加粗与万能破折号 | 一句话加粗三四处、连续用 `——` 连接分句 | 只在需要扫读定位的关键词加粗，拆成正常短句 |
| 复述背景与图表 | 开头大段复述模型结构；正文再把表格/图里的数字念一遍 | 读者能从表和图直接看到的数据，正文只点出关键差异 |

## 写作与润色步骤

1. **定调与删铺垫**：先删掉开头预告句、结尾套话，以及与表格/图表重复的文字。
2. **查黑话与虚词**：通读一遍，把所有内部工程黑话（如“门禁”“闭环”“收口”）、宣传词和空洞副词替换成具体事实或直接删除。
3. **核对语义与数据**：确认数字、单位、比较对象、限定条件、否定词、代码块与 frontmatter 一字未错；没有问题的句子不要为了显得改过而硬改。
4. **需要细查时**：按需查阅 [references/patterns-zh.md](./references/patterns-zh.md) 中的 A–F 组 31 条模式做逐项核验。
