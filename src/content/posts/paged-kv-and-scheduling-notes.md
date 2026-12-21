---
title: "单卡 LLM 推理的几个直觉：KV 带宽、分块 Prefill 与调度气泡"
description: "从 Arithmetic Intensity 与 KV Cache 显存估算出发，梳理单卡推理服务中常见的吞吐与尾延迟瓶颈。"
pubDate: 2026-12-21
tags: ["llm-inference", "kv-cache", "scheduling"]
---

在单张消费级 GPU（例如 16 GB 显存）上部署 LLM 推理引擎时，大多数性能问题都可以归结为两个约束：**Decode 阶段的显存带宽墙**，以及 **长上下文 Prefill 带来的尾延迟抖动**。

## 1. KV Cache 显存账先算清

对于使用 GQA（Grouped-Query Attention）的模型，单个 token 在所有层占用的 KV Cache 字节数为：

$$
\text{Bytes}_{\text{KV/token}} = 2 \times L \times n_{\text{kv}} \times d_{\text{head}} \times \text{sizeof}(\text{dtype})
$$

当上下文长度拉长或并发批次增大时，KV Cache 会迅速吃掉权重之外的大部分显存。采用固定页大小（如 16 tokens/page）的 Paged KV Cache 与前缀 Radix 复用，能显著降低外部碎片并复用多轮对话里的共享系统提示词。

## 2. Chunked Prefill 为什么能稳住 TPOT？

如果不做分块，一个 8K token 的长 Prefill 请求会独占计算单元数百毫秒，导致同一队列里正在解码的其他请求出现明显的 TPOT（Time Per Output Token）毛刺。

把长 Prefill 拆成固定 token 预算（token budget）的 chunk，与正在 Decode 的请求混批执行，就能把单步迭代耗时框定在可控范围内：

```cpp
// Minimal token-budget step scheduler sketch
struct StepBudget {
  int max_num_batched_tokens = 2048;
  int remaining_tokens = 2048;

  int allocate(int needed) {
    int granted = needed < remaining_tokens ? needed : remaining_tokens;
    remaining_tokens -= granted;
    return granted;
  }
};
```

## 3. CPU-GPU Overlap：别让调度器成为新瓶颈

在 CUDA Graph 把单个 Decode step 压到毫秒级甚至亚毫秒级之后，Python 侧的调度逻辑、采样同步和 host-to-device 元数据拷贝很容易变成显性气泡。将元数据准备、下一轮调度与当前 GPU kernel 执行做异步流水重叠，往往比单纯微调单个算子收益更稳。

> 本文为站点初始化示例短文，后续会补充基于真实压测数据的逐项剖析。
