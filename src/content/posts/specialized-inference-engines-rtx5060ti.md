---
title: "专用推理引擎实践：单卡 RTX 5060 Ti 16 GB 上的 qwen4-infer 与 inklingd"
description: "在 16 GB 显存和 30 GiB 内存下，为 Qwen4-35B-A3B 和 Inkling-2-Mini 从零写两套 C++20/CUDA 专用推理引擎的关键技术、统一评测与四条经验。"
pubDate: 2026-12-23
tags: ["ai-infra", "cuda", "inference-engine", "benchmark", "blackwell"]
draft: false
---

在单卡 **RTX 5060 Ti 16 GB（`sm_120f`）+ 30 GiB Host RAM** 约束下，针对 `Qwen4-35B-A3B` 与 `Inkling-2-Mini` 分别以纯 C++20 / CUDA 实现了两套专用推理引擎：**`qwen4-infer`（Gen-5）** 与 **`inklingd`（Gen-8）**。本报告记录两套引擎在统一框架 `infer-bench` 下的实测结果、核心实现要点及工程经验。

---

## 评测结果总览

所有引擎在同一硬件与一致约束下串行实测（RTX 5060 Ti 16 GB 锁定 `150 W`、Ryzen 5 9600X、30 GiB DDR5）。测试项包含：加盐防前缀缓存 Prefill（`2K–32K`）、比特级确定性 Decode、Shared-8K 固定并发（`BS=1..8`）、40 题能力与长上下文 RULER 评测，以及显存上限与零 Swap（`pswpout == 0`）门禁。

| 引擎（模型） | Decode 均值 | Prefill 均值 / 峰值 | Shared-8K 并发峰值 | 40 题通过率 (退化) | 峰值 VRAM / RSS | 零 Swap 门禁 |
|---|---:|---:|---:|---:|---:|---|
| **`qwen4-infer` Gen-5** (`Qwen4-35B-A3B`) | **246.5 tok/s** | **9,539 / 10,169 tok/s** | **554.7 tok/s** (`BS=8`) | 75.0% (1) | **14.52 / 4.47 GiB** | **PASS** |
| `Basalt v0.10.0` (`Qwen4-35B-A3B`) | 219.0 tok/s | 7,450 / 10,124 tok/s | 406.9 tok/s (`BS=8`) | **77.5%** (2) | 15.92 / 17.06 GiB | FAIL (`+4.8 GiB`) |
| `llama.cpp` (`Qwen4-35B-A3B` Q3_K) | 81.0 tok/s | 1,910 / 1,989 tok/s | 88.7 tok/s (`BS=4`) | 58.8% (7) | 15.70 / 11.68 GiB | FAIL |
| **`inklingd` Gen-8** (`Inkling-2-Mini`) | **117.5 tok/s** | **4,858 / 5,511 tok/s** | **197.2 tok/s** (`BS=8`) | 67.5% (**0**) | **15.22 / 4.58 GiB** | **PASS** |
| `Basalt v0.10.0` (`Inkling-2-Mini`) | 116.3 tok/s | 4,015 / 4,385 tok/s | 96.7 tok/s (`BS=1`) | **75.0%** (0) | 15.88 / 13.86 GiB | FAIL (`+70 MiB`) |
| `Strata-Inkling` (`SQ-15` / `NVFP4`) | 42.8 / 43.0 tok/s | 1,278 / 613 tok/s | 30.2 / 19.8 tok/s | 67.5% / 65.9% (1) | 15.92 / 15.61 GiB | FAIL (`+2.1–2.8 GiB`) |

实测结论：在两个赛道中，`qwen4-infer` 与 `inklingd` 均为**唯一通过 16 GB 显存上限与零 Swap 门禁**的引擎，在 Prefill、Decode 均值与多并发吞吐上均领先现有基线，并支持休眠释放显存与 8–11 秒透明唤醒。

---

## 一、`qwen4-infer`（Gen-5）：16 GB 全常驻方案

核心目标是消除 MoE 专家 PCIe 卸载与 248K 大词表带宽瓶颈，在 16 GB 显存内实现单流高速与多并发稳定。关键实现要点：

1. **EXL3-v3 全常驻 + 混合精度守卫**
   - 256 个专家全部用 EXL3-v3 Trellis 编码压进显存，彻底不做 PCIe 专家换入换出；Dense / 超连接走 NVFP4 与 MXFP8，但对短 Prefill（`M < 256`）切回 W4A16、Router 保留高精度，避免激活量化带偏输出。
   - KV Cache 默认用 `K8V8`（FP8），稀疏 Prefill 的 QK 保持 FP32 累加。最终稳在 **14.52 GiB VRAM / 4.47 GiB RSS**，跑满 49K 并发上下文（单流可跑到 128K NIAH 全过）。
2. **100% 比特精确的 6+2 Bit-Plane `Q8_0 lm_head`**
   - 248K 词表每步全读一遍太吃带宽。把 `Q8_0` 拆成高 6-bit 和低 2-bit 两个平面：先扫高 6-bit 配合 online-LSE 算出严格上界，直接筛掉绝大部分词，再只对少数候选回读低 2-bit 做精确归约。零精度损失，省 26.7 MiB 显存，并与 DFlash2 共享整个 `lm_head`。
3. **零 Page Cache 的 `io_uring` + `O_DIRECT` 异步 PLE**
   - `blk.1` 的超大 N-gram 词表既不进显存，也不走 OS `mmap`（一 `mmap` 就会把 30 GiB 内存的 Page Cache 撑爆、把进程挤进 Swap），改用 512 MiB 用户态热缓存 + `io_uring` `O_DIRECT` 在 `blk.0` 后面异步预读，基本藏掉了磁盘延迟。
4. **Linear-Replay-SSM GDN 与 SM120 融合算子**
   - 投机验证遇到拒绝时，不拷贝庞大的 GDN 状态快照，只缓存极小的每 token 中间量，用融合 `1R+1W` 线性重放核做精确提交和回滚；Prefill 侧配合 SM120 FP8-TC Trellis MoE 和融合 `HcMxfp8PreMix`，把 32K Salted Prefill 推到 **10,169 tok/s**。
5. **批量 DFlash2（`BS=1..4`）+ TurnRadix + 潮汐休眠**
   - 把 DFlash2 投机解码做成 CUDA Graph 批量版（`BS=1..4` 生效，`BS>=5` 自动退回 `T=1`），并精简草稿词表；配合按 `<|im_end|>` 对话边界切分的 `TurnRadix` 前缀缓存，以及 `POST /sleep` 休眠（显存清零至 **0.0 MiB**，**8.58 s** 自动拉起）。

![qwen4-infer 能力与吞吐帕累托前沿](../../assets/posts/specialized-inference-engines/qwen4-pareto.png)

![qwen4-infer 多并发吞吐与 p95 TTFT 扩展曲线](../../assets/posts/specialized-inference-engines/qwen4-concurrency.png)

---

## 二、`inklingd`（Gen-8）：原生分层与循环算子方案

面对 18.18 GiB 的官方原生权重（超出 16 GB 显存，且低比特重训易引发数值退化，实测 `llama.cpp IQ3_S` 出现 36 次退化、RULER 0%），`inklingd` 采用直接消费官方权重与动态分层的实现路线。关键实现要点：

1. **原生无重训分层（`native_tiered`）+ 提前预取**
   - 直接读官方 SafeTensors：把紧凑的 `L0–19 NVFP4` 专家全放 GPU，只把 `L20–23 MXFP8` 交给 O(1) GPU LRU 缓存和主机内存。
   - 在 Attention 阶段前就利用路由器信号重叠预取 Top-4 专家（实测命中率 **96.2%–96.6%**），配合 Pass-1 命中保护把 PCIe 抖动藏掉，同时把 Host RSS 压在 **4.58 GiB**、零 Swap。
2. **48-Visit 循环专有算子 + 44-Visit CUDA Mega-Graph**
   - 为 `sm_120f` 手写了持久化 NVFP4 MoE（带宽 **422–454 GB/s**）、MXFP8 持久化 GEMV（带 SWAR NaN 守卫）和 FP8 `lm_head`（**434 GB/s**）；给循环架构特有的 `MessageGate`、`AttnRes`、`SConv` 做了 FP32 FMA 与零栈溢出实现，并把前 44 次常驻访问整段打进 CUDA Mega-Graph。
3. **非对称 `K8V4` KV 压缩与 SpecVerify 注意力**
   - 48 轮循环对 Key 精度敏感、对 Value 宽容，所以用 `K8V4`（8-bit Key + 4-bit Value）省显存又不丢长文精度；投机验证注意力走 FP32 累加的 Tensor Core `P@V` 与环形 SWA 门控，稳跑 40K 并发上下文。
4. **在线 `kInt8` DSpark + TurnRadix 投机快照**
   - 加载时顺手把 DSpark 投机头在线量化成 INT8，显存从 `606 MiB` 压到 `357 MiB`（净省 **249 MiB** 留给 KV Cache），再把 `DSparkSlotSnapshot` 接进 TurnRadix，多轮对话直接复用投机状态。
5. **多并发显存安全垫 + 零退化复读检测**
   - 给 `BS>=4` 多批 CUDA Graph 预留 110 MiB 余量，峰值显存稳在 **15.22 GiB**；内置零堆分配的周期型 + 192 窗口局部 12-gram 复读检测，把 40 题能力评测的退化次数压到 **0**。

![inklingd 能力与吞吐帕累托前沿](../../assets/posts/specialized-inference-engines/inkling-pareto.png)

![inklingd 多并发吞吐与 p95 TTFT 扩展曲线](../../assets/posts/specialized-inference-engines/inkling-concurrency.png)

---

## 复盘：两套引擎沉淀出的四条通用原则

对比两套引擎的结果能很明显看到模型架构决定了天花板（Qwen4 靠 30 层线性注意力 + 全常驻，吞吐差不多是 Inkling-2-Mini 的 2 倍；Inkling-2-Mini 受限于 48 轮循环和 18 GB 原生权重，但专用分层还是把它从竞品的 ~43 tok/s 拉到了 117.5 tok/s，并撑住了 `BS=8` 并发）。

抛开具体模型，这两轮折腾下来最值钱的是四条消费级单卡推理引擎的通用原则：

1. **把内存和 Zero-Swap 当成第一约束**：在 16 GB VRAM + 30 GiB RAM 上，显存越过 `15.5 GiB` 或者放任 `mmap` Page Cache 膨胀，真实并发下很快就会触发隐蔽的 Swap 抖动。用 `O_DIRECT` / `POSIX_FADV_DONTNEED` 管住宿主内存、把 `pswpout == 0` 写进门禁，比盲目刷单流峰值实用得多。
2. **用非对称量化和局部高精度守卫替代「一刀切」**：KV Cache 用 `K8V8` / `K8V4`、短 Prefill 回退 W4A16、Router / MessageGate / AttnRes 守住 FP32 累加、大词表用 6+2 Bit-Plane 精确筛选——把比特数花在最敏感的数值路径上，才能既快又不掉点。
3. **让投机解码和连续批调度配合，而不是互斥**：单流投机不难做，但实际 Agent 负载经常是 `BS=2..8`。做 `BS=1..4` 批量投机 + `BS>=5` 无缝退避 + 对话边界 `TurnRadix` 快照复用，才能兼顾单流低延迟和多流吞吐。
4. **用「潮汐休眠 + 统一门禁」收口**：单卡机器经常要轮着跑不同模型，休眠释放显存并在 8–11 秒内透明自动拉起，再配上覆盖精度、长文、确定性和零 Swap 的统一评测门禁，才算一套能真正在本地长期服役的推理引擎。
