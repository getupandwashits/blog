---
title: "专用推理引擎实践：单卡 RTX 5060 Ti 16 GB 上的 qwen4-infer 与 inklingd"
description: "面向 Qwen4-35B-A3B 与 Inkling-2-Mini 两类异构稀疏架构，用纯 C++20/CUDA 从零构建两套专用推理引擎的关键技术拆解与统一评测报告。"
pubDate: 2026-12-23
tags: ["ai-infra", "cuda", "inference-engine", "benchmark", "blackwell"]
draft: false
---

## 为什么要做「专用推理引擎」

这一代开源大模型正在迅速走向**结构异构化**：不再是整齐划一的 Dense Transformer，而是混合了线性状态空间（GDN）、稀疏注意力（QSA）、超连接（Hyper-Connections）、超大规模 N-gram PLE 词表，或是将物理层循环展开的 Looped MoE 与原生混合微缩放量化（NVFP4 / MXFP8）。

把这类 26B–35B 级别的稀疏模型塞进**消费级单卡 RTX 5060 Ti 16 GB（`sm_120f`，448 GB/s GDDR7）+ 30 GiB Host RAM** 时，通用推理框架普遍暴露出三类瓶颈：

1. **显存与主机内存失控**：权重、KV Cache、大词表与操作系统 Page Cache 叠加，极易逼近 16 GB 显存红线或触发系统 Swap，导致延迟雪崩。
2. **模型特有几何无法端到端协同**：通用算子抽象很难把循环层消息门控、4-way 超连接、异步磁盘 PLE、批量投机解码与 CUDA Graph 拧成一条零同步流水线。
3. **高并发与长上下文难以兼得**：单流速度往往以牺牲并发批大小、前缀复用或长文精度为代价。

为此，我针对两款架构截然不同的模型，分别用纯 **C++20 / CUDA（`sm_120f`）** 从零构建了两套专用推理引擎——面向 `Qwen4-35B-A3B` 的 **`qwen4-infer`（Gen-5）** 与面向 `Inkling-2-Mini` 的 **`inklingd`（Gen-8）**，并用同一套自研评测框架 **`infer-bench`** 在完全一致的硬件环境下完成了端到端对比。

---

## 统一评测环境与核心总览

### 公平评测约束

所有参测引擎（两套自研引擎及 `Basalt`、`Strata`、`llama.cpp` 竞品）均在同一台机器与一致约束下串行实测：

- **硬件环境**：NVIDIA GeForce RTX 5060 Ti 16 GB（驱动 `595.112.07`，软件功耗墙统一锁定 `150 W`）+ AMD Ryzen 5 9600X（6C/12T Zen 5，`powersave` 策略）+ 30.0 GiB DDR5（`vm.swappiness=120`）。
- **防作弊与门禁**：
  - **Salted Prefill**：每次请求注入随机盐前缀，杜绝 Prefix Cache 虚高，覆盖 `2K / 8K / 16K / 32K` 与 `thinking=off/high`。
  - **Deterministic Decode**：`temperature=0` 跨轮比特级确定性校验，覆盖 `chat / coding / prose / structured_json` 四类负载。
  - **Multi-Concurrency**：共享 8K 前缀 `BS=1..8` 固定并发压测，统计总吞吐、单流速度、p95 TTFT 与 SLO Goodput。
  - **40 题能力与长文评测**：涵盖 Coding、Math & Logic、Tool-Calling、Structured Output 与 Long-Context RULER，并统计复读退化事件。
  - **16 GB + Zero-Swap 生产门禁**：要求系统峰值显存不越界且全程 `swap_delta = 0 MiB`、`pswpout = 0`。

### 核心结论一览

| 赛道 / 引擎 | Single Decode 均值 | Salted Prefill 均值 / 峰值 | 并发峰值 (Shared-8K) | 40 题能力通过率 (退化数) | 峰值 VRAM / Host RSS | Zero-Swap 门禁 | 潮汐休眠 VRAM / 唤醒 |
|---|---:|---:|---:|---:|---:|---|---|
| **`qwen4-infer` Gen-5** (`Qwen4-35B-A3B`) | **246.5 tok/s** | **9,539 / 10,169 tok/s** | **554.7 tok/s** (`BS=8`) | 75.0% (1) | **14.52 / 4.47 GiB** | **PASS** | **0.0 MiB / 8.58 s** |
| `Basalt v0.10.0` (`Qwen4-35B-A3B`) | 219.0 tok/s | 7,450 / 10,124 tok/s | 406.9 tok/s (`BS=8`) | **77.5%** (2) | 15.92 / 17.06 GiB | FAIL (`+4.8 GiB`) | 不支持 |
| `llama.cpp` (`Qwen4-35B-A3B` Q3_K) | 81.0 tok/s | 1,910 / 1,989 tok/s | 88.7 tok/s (`BS=4`) | 58.8% (7) | 15.70 / 11.68 GiB | FAIL (`pswpout=142K`) | 不支持 |
| **`inklingd` Gen-8** (`Inkling-2-Mini`) | **117.5 tok/s** | **4,858 / 5,511 tok/s** | **197.2 tok/s** (`BS=8`) | 67.5% (**0**) | **15.22 / 4.58 GiB** | **PASS** | **132 MiB\* / 11.40 s** |
| `Basalt v0.10.0` (`Inkling-2-Mini`) | 116.3 tok/s | 4,015 / 4,385 tok/s | 96.7 tok/s (`BS=1`) | **75.0%** (0) | 15.88 / 13.86 GiB | FAIL (`+70 MiB`) | 不支持 |
| `Strata-Inkling` (`SQ-15` / `NVFP4`) | 42.8 / 43.0 tok/s | 1,278 / 613 tok/s | 30.2 / 19.8 tok/s | 67.5% / 65.9% (1) | 15.92 / 15.61 GiB | FAIL (`+2.1–2.8 GiB`) | 不支持 |

> \* `inklingd` 休眠后进程级 PID VRAM 释放至 `0 MiB`，表中 `132 MiB` 为系统级显存基线读数。

一句话总结：**在两个模型赛道中，`qwen4-infer` 与 `inklingd` 分别是唯一通过 16 GB 显存预算与零 Swap 稳定门禁（Feasible Pareto Leader）的引擎**，同时把 Prefill、Decode 与多并发吞吐推到了当前单卡上限。

---

## 实践一：`qwen4-infer`（Gen-5）—— Qwen4-35B-A3B 全常驻极速架构

### 模型特征与核心难点

`Qwen4-35B-A3B` 共有 40 层，由 **30 层 GDN（Gated DeltaNet 线性状态机）+ 10 层 QSA（`head_dim=256` 稀疏注意力）** 交替构成，并引入 4-way Hyper-Connections、256 选 8 MoE、`blk.1` 超大 N-gram PLE 嵌入表与 248K 词表。它的工程痛点高度集中：

- **84% 访存税在 Dense 权重与大词表**：单步 Decode 激活参数虽小，但 30L GDN、10L QSA、40L 共享专家与 248K `lm_head` 构成了主要带宽压力。
- **35B 专家极易溢出 16 GB 显存**：一旦部分专家掉回 Host RAM，PCIe 往返或 Swap 立刻击穿延迟下限。
- **线性状态机 + 投机解码回滚难**：投机验证一旦部分拒绝，传统做法需要为多步保存庞大状态快照。

### 五项关键技术

1. **16 GB 全常驻量化与精度守卫**
   - 256 个 MoE 专家采用 **EXL3-v3 Trellis** 编码实现 100% GPU 常驻（零 PCIe 专家缺页）；Dense 与 4-way HC 路径使用混合 NVFP4 / MXFP8，同时对短 Prefill（`M < 256`）启用 W4A16 精度守卫、对 Router 保留高精度，避免激活量化引发的 KL 漂移。
   - KV Cache 默认采用 **`K8V8`（FP8）**，稀疏 Prefill 恢复无损 FP32 累加 QK MMA，在 **14.52 GiB VRAM / 4.47 GiB RSS** 内稳定支持 49K 并发上下文（单流可扩展至 128K NIAH 100% 命中）。
2. **100% Bit-Exact 的 6+2 Bit-Plane `Q8_0 lm_head`**
   - 针对 248K 词表投影带宽瓶颈，将 `Q8_0` 权重拆分为高 6-bit 与低 2-bit 平面：Pass-1 仅读高 6-bit 结合 online-LSE 确立严格上界并筛除绝大部分候选词，Pass-2 仅对极少候选词回读低 2-bit 并用 FP64 精确归约。实测零精度损失、节省 26.7 MiB 显存，且与 DFlash2 共享整块 `lm_head` 模块。
3. **零 Page Cache 的 `io_uring` + `O_DIRECT` 异步 PLE**
   - `blk.1` 的超大 N-gram 词表不进显存也不走 OS `mmap`（防止挤爆 30 GiB 内存触发 Swap），而是通过 512 MiB 用户态热缓存 + `io_uring` `O_DIRECT` 异步预读在 `blk.0` 计算期间完成隐藏。
4. **Linear-Replay-SSM GDN 与 SM120 融合算子**
   - 投机验证阶段不拷贝庞大的 GDN 状态快照，只缓存极小的每 token `(q, k, v, beta, alpha)` 中间量，配合融合 `1R+1W` 线性重放核完成精确提交与回滚；Prefill 路径结合 SM120 FP8-TC Trellis MoE、融合 `HcMxfp8PreMix`（消除 `[M, 8192]` BF16 显存往返）与 8Q 批处理稀疏注意力，将 32K Salted Prefill 推至 **10,169 tok/s**。
5. **批量 DFlash2（`BS=1..4`）+ TurnRadix + 潮汐休眠**
   - 投机解码不仅服务单流，还通过 CUDA-Graphed 批量草稿引擎覆盖 `BS=1..4` 并发（`BS>=5` 自动平滑退避至 `T=1`），并将 DFlash2 `draft_vocab` 精简至 `24576 + 2048 ctx`；配合 `<|im_end|>` 对话边界感知的 `TurnRadix` 前缀缓存与 `POST /sleep` 潮汐休眠（显存清零至 **0.0 MiB**、RSS 降至 **296 MiB**、**8.58 s** 自动唤醒）。

### 实测表现

- **单流 Decode**：8 组确定性负载均值 **246.5 tok/s**（`off/structured_json` 最高 **379.9 tok/s**，`off/coding` **282.2 tok/s**，p95 ITL 稳定在 `11.8–12.9 ms`），相较 `llama.cpp` 几何平均提速 **2.96×**，且 8/8 全部比特级确定性通过（`Basalt` 与 `Strata` 在相同测试中均未通过确定性校验）。
- **Salted Prefill**：`2K–32K` 均值 **9,539.1 tok/s**（`32K` TTFT 仅 `3.21 s`），相较 `llama.cpp` 提速 **4.87×**，全程曲线平稳，无 `Basalt` 在 `off/16K` 出现的吞吐断崖（`2,690 tok/s`）。
- **并发与能力**：Shared-8K 并发下 `BS=8` 总吞吐达 **554.7 tok/s**（p95 TTFT `256 ms`，SLO Goodput 100%），40 题能力评测 **75.0%**（Tool-Calling、Structured Output、Long-Context RULER 均 **100%**）。

![qwen4-infer 能力与吞吐帕累托前沿](../../assets/posts/specialized-inference-engines/qwen4-pareto.png)

![qwen4-infer 多并发吞吐与 p95 TTFT 扩展曲线](../../assets/posts/specialized-inference-engines/qwen4-concurrency.png)

---

## 实践二：`inklingd`（Gen-8）—— Inkling-2-Mini 原生分层与循环架构

### 模型特征与核心难点

`thinkingmachines/Inkling-2-Mini`（`Inkling2LoopForConditionalGeneration`）走了另一条极具挑战的路线：总参 26.4B，**24 个物理层在推理时循环展开为 48 次虚拟访问（Looped MoE，5.4B 循环激活）**，包含跨轮 `message_queries`、`AttnRes`、`SConv` 与无 RoPE 带偏置/Sink 注意力；其官方 SafeTensors 权重原生采用 `L0–19 NVFP4 + L20–23 MXFP8 + BF16 干路`，总体积高达 **18.18 GiB**（天然大于 RTX 5060 Ti 的 16 GB 显存），并配套 607 MiB 的 Markov DSpark MTP 投机头。

这意味着它无法像 `Qwen4` 那样靠离线重编码把全部专家硬塞进显存——强行重训成低比特 GGUF 会直接摧毁循环层的数值稳定性（实测 `llama.cpp IQ3_S` 出现 **36 次退化**、长上下文 RULER 掉到 **0%**）。

### 五项关键技术

1. **原生无重训分层（`native_tiered`）与预测性预取**
   - 直接零重训加载官方 SafeTensors：将体积紧凑的 `L0–19 NVFP4` 专家全量常驻 GPU，仅将 `L20–23 MXFP8` 专家置于 O(1) GPU LRU 缓存 + 互补 Host 内存。
   - 在注意力计算前利用路由器信号重叠预取 Top-4 分层专家（实测预测命中精度 **96.2%–96.6%**），配合 `kFrequencyAware` Pass-1 保护，几乎隐藏全部 PCIe 延迟，并将峰值 Host RSS 严格控制在 **4.58 GiB**、`0 MiB` swap。
2. **48-Visit 循环架构专用算子与 44-Visit CUDA Mega-Graph**
   - 针对 `sm_120f` 编写持久化 216-CTA、128B 合并访存的 BF16-mid NVFP4 MoE（带宽 **422–454 GB/s**，Prefill 达 **145.9 TFLOPS**）、MXFP8 持久化 GEMV + SWAR E4M3 NaN 守卫、`LdMatrixX2` FP8 `lm_head`（**434 GB/s**）。
   - 为循环架构特有组件实现精确 FP32 FMA `MessageGate`、单波 9-warp Router、零栈溢出（`STACK: 0`）`AttnRes` 与 Vec8 `SConv`，并将常驻的 `visits 0..43` 打包进 44-Visit 部分 CUDA Mega-Graph，大幅压低 CPU 发射开销。
3. **非对称 `K8V4` KV 压缩与 SpecVerify 注意力加速**
   - 保留 8-bit Key 防止 48 轮循环下的注意力分数漂移，同时将 Value 压缩至 4-bit 释放显存；投机验证阶段升级为直接 FP32 累加的 `P@V` Tensor Core MMA 与并行 `BS=8` 纯环形 SWA 门控，使统一服务稳定跑满 40K 并发上下文。
4. **紧凑 `kInt8` DSpark + TurnRadix 投机快照**
   - 加载时通过 `<= 8 MiB` 复用缓冲区在线将 3 层 DSpark 投机头量化为 INT8，显存从 `606 MiB` 压缩至 `357 MiB`（**净省 249 MiB** 反哺 KV 池），结合 SM120 Swap-AB W8A16 GEMM 提速草稿生成，并将 `DSparkSlotSnapshot` 接入 TurnRadix 前缀缓存，实现多轮对话秒级复用。
5. **多并发显存安全垫与零退化复读守卫**
   - 为 `BS>=4` 多批 CUDA Graph 预留 110 MiB 显存安全垫，把峰值系统显存稳稳锁在 **15.22 GiB**（距离 16 GB 上限留足 >400 MiB 余量）；同时内置零堆分配的周期型（`p=2..32`）+ 192 窗口局部 12-gram 复读检测器，彻底消除长思考链的死循环退化。

### 实测表现

- **单流 Decode**：8 组确定性负载均值 **117.5 tok/s**（峰值 **139.9 tok/s**，8/8 比特级确定性），力压 `Basalt`（116.3 tok/s，非确定性且 VRAM+Swap 双超标），相较 `Strata-Inkling SQ-15` 提速 **2.73×**。
- **Salted Prefill**：均值 **4,857.8 tok/s**（`16K` 峰值 **5,511.3 tok/s**，`32K` **5,224.1 tok/s**），相较 `Basalt` 领先 **+21% ~ +30%**，相较 `Strata-Inkling SQ-15` 提速 **3.80×**。
- **多并发统治力**：Shared-8K 下 `BS=1 -> BS=8` 持续线性抬升至 **197.2 tok/s**（p95 TTFT `825 ms`，100% SLO Goodput）；而 `Basalt` 在 `BS=2/4` 时即发生显存/调度退化（总吞吐反降至 `73–82 tok/s`，TTFT 飙升至 `5.5–5.9 s`）。
- **稳定性与能力**：全量评测 **0 次退化事件**，Tool-Calling 与 Structured Output 均 **100%**，RULER 长上下文 **91.7%**；离线 200K 词表 Stage-1 Golden Truth 对齐 **4/4 Top-1 (100%)**、Mean KL 仅 `0.0185`。

![inklingd 能力与吞吐帕累托前沿](../../assets/posts/specialized-inference-engines/inkling-pareto.png)

![inklingd 多并发吞吐与 p95 TTFT 扩展曲线](../../assets/posts/specialized-inference-engines/inkling-concurrency.png)

---

## 横向复盘：两套引擎教会我的四条工程法则

把 `qwen4-infer` 与 `inklingd` 放在一起对照，能直观看到**模型架构如何决定 Roofline**：

- `Qwen4-35B-A3B` 依靠 30 层线性注意力 + EXL3 全常驻，单流与并发吞吐分别是 `Inkling-2-Mini` 的 **2.05×** 与 **2.81×**；
- `Inkling-2-Mini` 因 48 次循环访问和 18.18 GiB 原生权重天然受制于更高的访存/计算密度，但专用分层与循环算子依然把它从竞品的 ~43 tok/s 拉升至 **117.5 tok/s**，并把唯一可部署的并发上限推到 `BS=8`。

剥离具体模型细节，两轮实战沉淀出四条消费级单卡推理引擎的通用设计原则：

1. **把内存与 Zero-Swap 预算当成一等公民**：在 16 GB VRAM + 30 GiB RAM 的机器上，超过 `15.5 GiB` VRAM 或放任 `mmap` Page Cache 膨胀，都会在真实多轮/高并发下触发隐蔽的 Swap 抖动。用 `O_DIRECT` / `POSIX_FADV_DONTNEED` 管住宿主内存、把 `pswpout == 0` 写入 CI 门禁，比盲目追单流峰值重要得多。
2. **用非对称量化与局部高精度守卫替代「一刀切」压缩**：KV Cache 采用 `K8V8` / `K8V4`、短 Prefill 回退 W4A16、Router / MessageGate / AttnRes 守住 FP32 累加、大词表用 6+2 Bit-Plane 精确筛选——把比特数花在最敏感的数值路径上，才能同时保住精度与速度。
3. **让投机解码与连续批调度协同，而非互斥**：单流投机容易做，但真实 Agent 场景常常是 `BS=2..8` 并发。通过 `BS=1..4` 批量投机 + `BS>=5` 无缝退避 + 对话边界 `TurnRadix` 状态快照复用，才能做到单流低延迟与多流高吞吐兼得。
4. **用「潮汐休眠 + 统一门禁」打通工程闭环**：单卡机器往往需要多模型轮转共存，Level-2 `POST /sleep` 释放显存并在 8–11 秒内透明自动唤醒，配合覆盖精度、长上下文、确定性与零 Swap 的统一 `infer-bench` 门禁，才是真正可日常服役的本地推理基础设施。
