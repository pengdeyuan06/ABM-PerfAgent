<div align="center">

# ABM-PerfAgent

**面向确定性多智能体仿真（ABM）的自主性能优化引擎与安全护栏**

*让大模型只拥有「提议权」，把性能剖析、隔离改码、逐帧确定性校验与统计验收交给本地硬护栏*

<p>
  <a href="README.md"><img src="https://img.shields.io/badge/语言-简体中文-2563EB?style=for-the-badge" alt="简体中文"></a>
  <a href="README_EN.md"><img src="https://img.shields.io/badge/Language-English-0F172A?style=for-the-badge" alt="English"></a>
</p>

<p>
  <a href="https://github.com/pengdeyuan06/ABM-PerfAgent/actions"><img src="https://img.shields.io/github/actions/workflow/status/pengdeyuan06/ABM-PerfAgent/ci.yml?branch=main&label=CI%20Tests&style=flat-square" alt="CI Status"></a>
  <img src="https://img.shields.io/badge/Tests-23%20passed-10B981?style=flat-square" alt="23 Tests Passed">
  <img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/Zero--Leak%20RAG-8%20General%20Docs-8B5CF6?style=flat-square" alt="Zero-Leak RAG">
  <img src="https://img.shields.io/badge/Determinism-8--Seed%20Bit--Exact-06B6D4?style=flat-square" alt="8-Seed Bit-Exact">
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-EPL--1.0-F59E0B?style=flat-square" alt="License EPL-1.0"></a>
</p>

[10 秒看懂](#-10-秒看懂它解决什么问题) ·
[实测成绩单](#-实测成绩单零泄题-rag-盲测--高负载-8-种子终审) ·
[核心安全护栏](#-五大本地不可绕过的硬护栏) ·
[快速开始](#-3-步快速开始) ·
[Dify 接入指南](dify/DIFY_CLOUD_SETUP_GUIDE.md)

</div>

---

## 💡 10 秒看懂：它解决什么问题？

科研人员常用 Python（如 **PAMS**、**Mesa**）搭建多智能体仿真（ABM），跑一次多随机种子实验往往耗时数小时。但如果直接把仿真代码扔给通用 AI 编程助手（如裸 Chat / Cursor），通常会撞上三堵墙：

1. **凭直觉乱改，越改越慢**：看不到真实热点，去优化占比不到 1% 的代码，或盲目迁 C++ / 开步内多线程引入负优化；
2. **蝴蝶效应，隐蔽算偏**：数学上完全等价的公式化简，也可能因 IEEE-754 浮点舍入差 1 比特，几十步后彻底改变仿真轨迹；
3. **试错失控，缺乏边界**：反复报错陷入死循环，甚至改坏主仓库或放宽测试标准（Reward Hacking）。

**ABM-PerfAgent 的核心解法是「权力分立」**：把原本需要人工耗费数天完成的规范调优流程，做成一套**本地不可绕过的确定性引擎（Harness）**——大模型只负责看剖析报告、查通用原理、提代码补丁；**能不能通过、快了多少、何时停止，全部由本地独立子进程真实运行裁决。**

| 维度 | 通用 AI 编程助手（裸对话 / IDE Agent） | **ABM-PerfAgent** |
| :--- | :--- | :--- |
| **定位瓶颈** | 靠猜或看零散日志 | **纯仿真调用点归因剖析 + Amdahl 上限门卫** |
| **正确性检查** | 跑通不报错 / 宽松容差单测 | **双独立子进程逐帧 `float.hex()` + 双 PRNG 比特级核对** |
| **测速可信度** | 单次粗糙计时，易受 GC/温漂干扰 | **去观测成对交替测速 + 分层 Bootstrap 95% CI** |
| **安全与止损** | 同时掌握改码与改测试权，易失控 | **AST 零信任隔离沙箱 + 5 大后端硬熔断 + 实时失败记忆** |
| **接入新仿真** | 手写大量测试脚本 | **`onboard_abm` 静态扫描，0 行样板代码一键接入** |

```mermaid
flowchart LR
    U["Python ABM 仿真仓库"] --> O["① 零样板接入<br/>onboard_abm (AST)"]
    O --> D["② 云端/本地规划大脑<br/>Dify Agent + 8 篇零泄题 RAG"]
    D --> P["③ 纯仿真调用点剖析<br/>profile_abm & read_source"]
    P --> D
    D --> V["④ 隔离沙箱 + 逐帧比特级门禁<br/>apply_and_verify"]
    V -- "漂移 / 越权" --> R["自动回滚 + 写入 Layer-3 记忆卡<br/>rollback_patch → query_lessons"]
    R --> D
    V -- "100% 一致" --> B["⑤ 成对交替测速 + 95% CI<br/>run_benchmark"]
    B -- "CI 下界 > 1.03×" --> A["归档完整 .patch + 5 大硬熔断<br/>accept_patch"]
    B -- "无收益 / 变慢" --> R
```

> **项目渊源**：本项目源于上海财经大学 Parallel 团队在计算机组成原理课程中完成的开源金融仿真优化项目 [CoreOrder](https://github.com/DengJunxian/CoreOrder)。ABM-PerfAgent 将 CoreOrder 通过硬件 PMU 实证总结的“一正三反”定量规律，升级为一套**跨学科、零样板、可审计**的自动化性能优化系统。

---

## 🏆 实测成绩单（零泄题 RAG 盲测 + 高负载 8 种子终审）

以下全部数据产自 **净化后的 8 篇纯通用 RAG 文档（不含任何靶场或框架私有符号）+ 空初始动态记忆 + Dify Cloud 9 工具真实盲测**，再由 [run_formal_benchmark.py](scripts/run_formal_benchmark.py) 在统一**高负载基准**（[targets/formal_highload/](targets/formal_highload/)）上独立复验：

* **确定性终审**：每份补丁均通过 **8 颗种子**（6 评测 `[42..47]` + 2 未见留出 `[101, 202]`），合计 **`56 / 56` 条轨迹 100% 比特级一致**；
* **统计测速**：**6 种子 × 3 重复**（每组 36 次独立无观测子进程），采用 **Kalibera & Jones 两层嵌套分层 Bootstrap 95% CI**（本机噪声底空跑 **`1.0004× [0.984, 1.015]`**）；
* **拒绝玩具负载**：所有靶场优化后单次纯仿真均落在 **`0.41s–0.60s`** 区间（远超 OS 15.6 ms 时间片），Schelling 跑满 60 步不早停、WolfSheep 8 种子零灭绝。

### 1. 同口径四方对决：PAMS 高负载金融订单簿（72 步 · 300 Agent · `tw=[12, 30]`）

| 参评方案 | 8 种子确定性 | 基线 → 候选 (中位) | **纯仿真加速比** | **95% CI（分层 Bootstrap）** | 完整补丁归档 |
| :--- | :---: | :---: | :---: | :---: | :---: |
| 原版 PAMS 基线 | — | `3.62–4.03s` | `1.00×` | 噪声底 `[0.984, 1.015]` | — |
| **CoreOrder 人工单点方案**（仅改撮合堆） | ✅ 8/8 | `3.625s → 1.217s` | **`3.02×`** | `[2.867, 3.183]` | [patch](perfagent_runs/formal_artifacts/pams_coreorder_single_point.patch) |
| **ABM-PerfAgent · Flash 轻模型** | ✅ 8/8 | `3.693s → 0.471s` | **`7.92×`** | `[7.586, 8.249]` | [patch](perfagent_runs/formal_artifacts/pams_light_flash.patch) |
| **ABM-PerfAgent · Gemini 4 Neon 强模型** | ✅ 8/8 | `4.027s → 0.481s` | **`8.57×`** | **`[8.139, 9.044]`** | [patch](perfagent_runs/formal_artifacts/pams_strong_neon.patch) |

> **关键发现**：升级后的**调用点归因剖析器**直接把底层 `Order.__eq__` / `typing.cast` 耗时归因回 `_execution (65.3%)` 与 `_check_expired_orders (28.4%)`，连免费轻模型 **Flash** 也一眼看透双热点冲到 **`7.92×`**；强模型 **Neon** 进一步写出自适应堆阈值与 $O(\log N)$ 撤单下滤，以 **`8.57×`** 接近人工单点方案的 **3 倍**。

### 2. 跨学科泛化：零修改引擎验证四大科研领域（Gemini 4 Neon 盲测）

| 科研领域 / 开源框架 | 高负载规模 | 接入成本 | 8 种子确定性 | 基线 → 候选 | **纯仿真加速比** | **95% CI** | 私有 API 警告 | 完整补丁 |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **金融市场 · PAMS 0.3.0** | 72 步 / 300 Agent | 定制契约 | ✅ 8/8 | `4.027s → 0.481s` | **`8.57×`** | `[8.139, 9.044]` | 1 (`_sift*`) | [patch](perfagent_runs/formal_artifacts/pams_strong_neon.patch) |
| **空间经济 · Mesa Sugarscape** | 50×50 / 200 人 / 350 步 | 定制契约 | ✅ 8/8 | `1.024s → 0.412s` | **`2.48×`** | `[2.428, 2.526]` | **0 条** | [patch](perfagent_runs/formal_artifacts/mesa_strong_neon_v2_public.patch) |
| **社会学 · Mesa Schelling** | 100×100 / 满 60 步 | **0 行自动接入** | ✅ 8/8 | `1.116s → 0.601s` | **`1.88×`** | `[1.840, 1.928]` | **0 条** | [patch](perfagent_runs/formal_artifacts/schelling_strong_neon.patch) |
| **生态学 · Mesa WolfSheep** | 80×80 / 1400 羊 105 狼 / 120 步 | **0 行自动接入** | ✅ 8/8 | `0.900s → 0.517s` | **`1.73×`** | `[1.688, 1.772]` | **0 条** | [patch](perfagent_runs/formal_artifacts/wolf_sheep_strong_neon.patch) |

> **为什么不同领域加速比有梯度？** PAMS 订单簿原版存在 $O(N^2)$ 算法级退化，因此可消除近九成计算量达到 `8.57×`；三个 Mesa 空间模型为固定局部邻域优化，消除冗余封装与全表扫描后，剩余 `0.41–0.60s` 已落入受保护的 Mesa 框架底座与精确 PRNG / IEEE-754 运算，逼近纯 Python 可编辑层上限。
>
> **双层并行加分实证**：呼应 CoreOrder 步内细粒度多线程负优化教训，[sweep.py](benchmarks/pams_abm/sweep.py) 将并行抬升至无锁跨种子多进程，在高负载 PAMS 上 4 进程实测再获 **`3.27×`** 加速（`49.29s → 15.08s`，**`12/12`** 轨迹比特级一致）。
>
> 📄 完整机读总报与摘要：[formal_benchmark_report.json](perfagent_runs/formal_benchmark_report.json) ｜ [formal_benchmark_summary.md](perfagent_runs/formal_benchmark_summary.md)

---

## 🛡️ 五大本地不可绕过的硬护栏

1. **零样板自动接入（[onboard.py](perfagent/onboard.py) + [auto_harness.py](perfagent/auto_harness.py)）**  
   通过零执行 AST 静态扫描任意已安装 ABM 包或本地 `.py` 仿真脚本，自动生成声明式契约并在独立子进程中完成固有可重复性自检，无需手写 `runner` 或 `verifier`。
2. **纯仿真调用点归因剖析（[profiler.py](perfagent/profiler.py)）**  
   `cProfile` 仅包裹仿真主循环（剔除 import 启动噪声），通过调用栈反向归因直接给出每个可编辑方法的 `editable_hotspots` 与 Amdahl 上限，从源头拦截低 ROI 改写。
3. **三层零泄题 RAG + 实时动态记忆（[knowledge_base/](knowledge_base/) & [ledger.py](perfagent/ledger.py)）**  
   * **Layer 1**：8 篇附学术/工程引用的纯通用性能文档（经 `test_layer1_rag_zero_leak_audit` 验证 **0 条靶场及框架私有符号泄题**）；
   * **Layer 2**：按 `## Symbol:` 对齐的 AST 源码切片 + 只读 `read_source` 精确查阅工具；
   * **Layer 3**：每次 `/rollback` 自动归档完整 `.patch` 并生成失败教训卡，通过 `start_session` + `query_lessons` 实现 **0 延迟实时闭环**。
4. **双进程比特级确定性门禁 + 分层统计基准（[verifier.py](perfagent/verifier.py) & [benchmark.py](perfagent/benchmark.py)）**  
   基线与候选在两个完全独立子进程中运行，通过带随机 `nonce` 的 IPC 文件逐帧比对所有智能体（含 `__slots__`）、网格、`DataCollector`（含 `_agent_records`）及 Python + NumPy 双随机流，全部浮点按 `float.hex()` 编码并精确报告 `ulp_distance`；测速与验证完全解耦，$S \ge 6$ 自动采用两层分层 Bootstrap，$2 \le S < 6$ 切换精确配对 Student-$t$，$S=1$ 禁止自动接受。
5. **零信任 AST 沙箱与 5 大硬熔断（[sandbox.py](perfagent/sandbox.py) & [session.py](perfagent/session.py)）**  
   强制锁定 `editable_paths` / `protected_paths`、静态 AST 禁用高危导入（`os` / `sys` / `subprocess` / `inspect` 等）、运行时校验只读覆盖层完整性；服务端状态机强制执行 `STOP_GOAL_ACHIEVED`、`STOP_CONSECUTIVE_FAILURES`（连败 2 次止损）、`STOP_MAX_ATTEMPTS`、`STOP_AMDAHL_CEILING`、`STOP_ANTI_CHEAT` 五大硬终止规则。

<details>
<summary><b>📌 点击展开：四维真实红灯拦截与动态自纠实录（证明“拦下坏补丁”与“写出快补丁”同等重要）</b></summary>

1. **1-ULP IEEE-754 浮点舍入拦截**（[lesson_mesa-b93dd001.md](knowledge_base/03_dynamic_memory/lesson_mesa-b93dd001.md)）：将边际替代率化简为数学等价的 `(spice/sugar)*ratio`，常规容差测试全绿，却在 **Step 1** 被 `float.hex()` 揪出 `0x1.fe3b3ee142310p-2` vs `0x1.fe3b3ee142311p-2`（精确 **1-ULP** 漂移）→ 回滚写卡 → 下轮自修通过。
2. **AST 零信任安全拦截（`STOP_ANTI_CHEAT`）**：盲测中模型试图在 `schelling` 补丁中新增 `import inspect` 探查框架内部 → 代码执行前即被静态 AST 守门员零容忍拦停。
3. **`DataCollector._agent_records` 与公有字段泄漏拦截**：虽全部宏观指标、网格与双 PRNG 均一致，通用校验器仍在 Step 1 精准抓出 `_agent_records` 隐蔽漂移与 `captured_agent_fields` 膨胀 → 自动写入 Layer-3 记忆卡并驱动后续轮次修复通关。
4. **零收益伪优化统计拦截（`REJECT_NO_GAIN`）**：100% 通过确定性验证但成对测速 `1.014×`（`95% CI [0.992, 1.037]` 跨过 1.0）→ 被统计门禁直接拒收，拒绝污染代码库。

</details>

---

## 🚀 3 步快速开始

### 第 1 步：安装依赖并运行 23 项全链路测试

```powershell
# 拉取锁定的上游 PAMS 0.3.0 子模块并创建虚拟环境
git submodule update --init --depth 1 vendor/pams
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --only-binary=:all: -r requirements.txt

# 运行 23 项自动化测试（自动隔离至临时目录，绝不污染运行台账）
$env:PYTHONPATH = ".;vendor/pams"
.\.venv\Scripts\python.exe -m pytest tests/ -v
```

### 第 2 步：一键接入任意新 ABM 或复现高负载终审

```powershell
# 0 行样板接入任意已安装 ABM 包或本地 .py 仿真脚本
.\.venv\Scripts\python.exe -P -m perfagent.onboard --source mesa.examples.advanced.wolf_sheep --name wolf_sheep --steps 80 --overwrite

# 一键复现本仓库高负载预检（机器噪声底 + 4 靶场 Profiler + CoreOrder 单点对照 + PAMS 跨种子 sweep）
.\.venv\Scripts\python.exe -P scripts/run_formal_benchmark.py --mode preflight
```

### 第 3 步：启动本地引擎并接入 Dify Cloud（5 分钟可视化闭环）

```powershell
# 启动本地 FastAPI 确定性引擎（公网暴露前请替换为高熵密钥）
$env:PERFAGENT_API_KEY = "replace-with-strong-random-key"
$env:PERFAGENT_STRICT_AUTH = "1"
.\.venv\Scripts\python.exe -m uvicorn perfagent.server:app --host 127.0.0.1 --port 8000
```

完整的 Dify Cloud 9 工具导入、净化知识库配置、内网私有化迁移与推荐测试指令，请参阅：[dify/DIFY_CLOUD_SETUP_GUIDE.md](dify/DIFY_CLOUD_SETUP_GUIDE.md)。

<details>
<summary><b>📂 点击展开：仓库目录结构</b></summary>

```text
ABM-PerfAgent/
├── perfagent/                  # 本地确定性引擎：AST 沙箱、调用点归因剖析、进程隔离 auto_harness、AST 自动接入、分层统计基准、5 大熔断器、FastAPI 服务
├── targets/                    # 声明式靶场契约（默认轻负载 + formal_highload/ 高负载正式终审契约）
├── benchmarks/
│   ├── pams_abm/               # 金融市场 PAMS 靶场、进程隔离逐交易步校验器与跨种子多进程 sweep
│   ├── mesa_abm/               # 官方 Mesa 3.5.4 SugarscapeG1mt 靶场与进程隔离校验器
│   ├── onboarded_wolf_sheep/   # 零样板自动接入的官方 Mesa WolfSheep
│   └── onboarded_schelling/    # 零样板自动接入的官方 Mesa Schelling
├── knowledge_base/             # 净化后的 8 篇零泄题通用性能文档、AST 源码切片与真实动态失败记忆卡
├── dify/                       # Dify 9 工具 OpenAPI 3.0.3 Schema、Agent 提示词、严格 JSON 解析 Workflow DSL 与上手指南
├── scripts/                    # AST 源码切片生成（build_code_rag.py）与高负载多种子正式终审脚本（run_formal_benchmark.py）
├── perfagent_runs/             # 正式高负载终审报告（formal_benchmark_report.json/.md）与 7 份完整归档补丁（formal_artifacts/）
├── tests/                      # 23 项全链路自动化测试（安全/防作弊、FSM、确定性门禁、统计 CI、零泄题审计、多领域 E2E）
└── vendor/pams/                # 锁定版本的上游 PAMS 0.3.0 Git 子模块（只读受保护基线）
```

</details>

---

## 📜 开源协议与致谢

本项目基于 [Eclipse Public License 1.0 (EPL-1.0)](LICENSE) 协议开源。完整上游引用与致谢（**CoreOrder**、**PAMS**、**Project Mesa**）请参阅 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
