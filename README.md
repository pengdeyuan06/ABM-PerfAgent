# ABM-PerfAgent

**面向确定性多智能体仿真（ABM）的自主性能优化 Agent 与确定性验证护栏**

本项目源于上海财经大学 Parallel 团队在计算机组成原理课程中完成的开源金融仿真优化项目 [CoreOrder](https://github.com/DengJunxian/CoreOrder)，进一步将其中的“一正三反”实证经验抽象、泛化并工程化为一套**契约驱动、零样板接入、跨框架通用的自主性能优化 Agent 与确定性沙箱引擎（Harness）**，完整接入 **Dify Cloud**（支持自主多轮 Agent 模式与固定 Workflow 模式）及 **三层零泄题 RAG 知识库**。

> **核心定位**：不是取代人类做汇编级深水区极限压榨，而是把“原本需要人工花几天做 Profile → 查瓶颈 → 写补丁 → 踩 Amdahl 负优化坑 → 排查浮点蝴蝶效应”的流程，压缩为 **60 秒自动化闭环**，在 **100% 比特级确定性保底** 下，跨领域、零代码接入任意 Python 多智能体仿真仓库并产出经统计显著性验证的高性价比优化补丁。

---

## 架构总览：为什么 ABM 优化不同于普通代码优化？

```mermaid
flowchart LR
    U["用户自然语言指令 / 任意 Python ABM 仓库"] --> O["onboard_abm（可选）<br/>AST 静态扫描 + 0 行样板生成契约"]
    O --> D["Dify Cloud Agent<br/>(Function Calling + 三层零泄题 RAG)"]
    D --> P["profile_abm<br/>纯仿真 4-Phase 剖析 + Amdahl 上限"]
    P --> D
    D --> V["apply_and_verify<br/>隔离沙箱 + AST 热替换 + 逐仿真步比特级门禁"]
    V -- "确定性漂移 / 越权" --> R["rollback_patch<br/>自动回滚 + 生成第 3 层动态失败记忆卡"]
    R --> D
    V -- "100% 确定性通过" --> B["run_benchmark<br/>去观测分种子成对测速 + Bootstrap 95% CI"]
    B -- "CI 下界 > 1.03×" --> A["accept_patch<br/>写入可审计台账 + 检查 5 大硬终止熔断"]
    B -- "无收益 / 负优化" --> R
```

针对多智能体仿真（Agent-Based Modeling）区别于普通 Web/算法代码的 5 大领域特性，本系统构建了 5 层专属工程护栏：

1. **逐仿真步蝴蝶效应与 PRNG 确定性门禁**（[verifier.py](perfagent/verifier.py) / [auto_harness.py](perfagent/auto_harness.py)）：
   - 仿真系统具有强非线性混沌特性——一个最低有效位（1-ULP）的 IEEE-754 浮点舍入差异，会在几十步后演变成完全不同的市场成交价或智能体轨迹。
   - 门禁在**每一个仿真步**比对宏观指标、微观智能体/成交事件、完整逻辑环境（订单簿 / 50×50 资源网格）及 Python + NumPy 双 PRNG 内部状态，所有浮点按 `float.hex()` 精确编码，一旦分歧立即定位到精确的 `first_divergence_step` 与 `divergence_channel`。
2. **纯仿真 4-Phase ABM 剖析与 Amdahl 理论上限门卫**（[profiler.py](perfagent/profiler.py)）：
   - `cProfile` 严格只包裹主仿真循环（剔除 Python/NumPy/Mesa 的 import 启动噪声），将耗时自动归类为 `environment_state` / `agent_decision` / `scheduler_rng` / `other` 四个 ABM 阶段，并计算各阶段的 Amdahl `4×` 与 `∞` 理论上限，从源头拦截低 ROI 的 C++ FFI 或小批量多线程负优化。
3. **ABM 双层并行策略**（[sweep.py](benchmarks/pams_abm/sweep.py)）：
   - 针对 ABM 步内强同步栅栏与小批量特点，规避步内细粒度多线程同步开销，将并行度抬升至无锁跨随机种子（Cross-Seed）多进程蒙特卡洛参数扫描（实测 `10/10` 轨迹完全一致）。
4. **去观测分种子成对基准与 Bootstrap 95% CI**（[benchmark.py](perfagent/benchmark.py)）：
   - 严格将“逐帧轨迹验证”与“无观测计时”解耦；在每个随机种子下采用交替块顺序（Baseline/Candidate 交替）消除机器温漂，输出种子级 Bootstrap **95% 置信区间**，仅当 CI 下界显著 `> 1.03×` 才允许接受。
5. **5 大后端硬终止熔断器 & 防作弊 AST 沙箱**（[session.py](perfagent/session.py) / [sandbox.py](perfagent/sandbox.py)）：
   - 强制锁定 `editable_paths` 与 `protected_paths`（严禁 Agent 修改上游基线或检验器），采用 AST 方法/类级热替换（`symbol_edits`）根治 LLM 缩进漂移；
   - 后端状态机硬执行 5 条终止规则：`STOP_GOAL_ACHIEVED`（达标即停）、`STOP_CONSECUTIVE_FAILURES`（连续失败 2 次自动 `BLOCKED` 止损）、`STOP_MAX_ATTEMPTS`（预算耗尽）、`STOP_AMDAHL_CEILING`（理论收益不足）、`STOP_ANTI_CHEAT`（触碰受保护文件零容忍立即终止）。

---

## 四大科研领域实测成绩单（零修改 Harness 引擎代码）

以下所有实测数据均在**严格零泄题通用 RAG**（`knowledge_base/01_general_perf_docs/` 经正则审计 0 条靶场剧透）+ **Dify Cloud 自主 Agent 闭环**下真实跑出，采用 `3 seeds × 3 repeats` 交替成对测速与 Bootstrap 95% 置信区间，全部原始记录留存于本地运行台账（`ledger.jsonl`）：

| 科研领域 / 靶场 | 开源仿真框架 | 接入成本 | 轻模型 (3.5 Flash) | **强模型 (Gemini 4 Neon)** | 确定性门禁与真实自纠亮点 |
| :--- | :--- | :---: | :---: | :---: | :--- |
| **金融市场** (`pams`) | 上游 **PAMS 0.3.0**（连续双向拍卖订单簿） | 定制契约 | `1.37×` (`[1.329, 1.427]`, 3/3 轮) | **`4.91×`** (`[4.547, 5.161]`, **1/3 轮达标熔断**) | 36/36 步（154 笔成交、3,694 笔过期、完整订单簿与 PRNG）100% 一致；自主写出增量 `heappush` + `O(log N)` 尾替换 + `id()` 单趟过滤，超越手写参考补丁（`4.67×`） |
| **空间经济** (`mesa`) | 官方 **Mesa 3.5.4 `SugarscapeG1mt`**（糖香料双边贸易） | 定制契约 | `1.21×` (`[1.180, 1.229]`, 3/3 轮) | **`1.41×`** (`[1.389, 1.433]`, **2/3 轮达标熔断**) | 50/50 步（3,925 笔成交、90 名交易者、50×50 双网格、双随机流）100% 一致；实测抓出 **1-ULP 浮点漂移** 与 **网格属性层漂移** → 自动回滚写入记忆卡 → 下一轮自修通过 |
| **生态学** (`wolf_sheep`) | 官方 **Mesa 3.5.4 `WolfSheep`**（捕食者-猎物生态） | **0 行**（`POST /onboard` 自动接入） | — | **`1.97×`** (`[1.906, 2.036]`, **1/3 轮达标熔断**) | 80/80 步通用比特级门禁 100% 一致（995 智能体、DataCollector 与双 PRNG）；跨文件构建 $O(1)$ 增量狼/羊/草地索引，大幅超越手写参考补丁（`1.31×`） |
| **社会学** (`schelling`) | 官方 **Mesa 3.5.4 `Schelling`**（空间隔离模型） | **0 行**（Dify 一句指令自动接入） | — | **`2.01×`** (`[1.934, 2.129]`, **1/3 轮达标熔断**) | **完全未见过的第 4 领域**：一句自然语言自动接入 + 跨 `agents.py`/`model.py` 双文件增量邻居计数重构 + 预计算 IEEE-754 精确阈值查表，一发通关 |

> **Amdahl 规律实证**：四个靶场的实测加速比梯度（`4.91×` → `2.01×` → `1.97×` → `1.41×`）与各自可编辑层热点占比高度吻合，且在 4 个全新或开源靶场上 **全部触发 `STOP_GOAL_ACHIEVED` 自主达标熔断**，其中 PAMS（`4.91×` vs `4.67×`）与 WolfSheep（`1.97×` vs `1.31×`）均超越人工手写参考补丁。

---

## 零样板一键自动接入（`0` 行手写测试床代码）

为了让任意科研团队无需手写 `runner.py` 或 `verifier.py` 即可接入自己的 Python 仿真项目，本项目内置了 **AST 静态接入器（[onboard.py](perfagent/onboard.py)）** 与 **通用零样板运行/校验引擎（[auto_harness.py](perfagent/auto_harness.py)）**：

```powershell
# 一条命令接入任意已安装 ABM 包，或任意本地 .py 仿真脚本/目录
.\.venv\Scripts\python.exe -P -m perfagent.onboard --source mesa.examples.advanced.wolf_sheep --name wolf_sheep --steps 80
```

也可以直接在 **Dify 对话框** 中用一句自然语言触发 7 号工具 `onboard_abm`（`POST /onboard`）：
1. **静态 AST 扫描**：零代码执行识别 Model / Scenario / Agent 类与热点阶段；
2. **自动隔离与契约生成**：生成隔离可编辑包、`targets/<name>.yaml` 与第二层 RAG 代码切片（**0 行自定义 runner/verifier**）；
3. **固有可重复性自检门禁**：在优化开始前先跑两遍干净基线子进程对比，确认目标仓库自身 100% 确定，再进入自主优化闭环。

---

## 三层零泄题 RAG 知识库设计

| 层级 | 目录 | 内容与防作弊边界 |
| :--- | :--- | :--- |
| **Layer 1：通用性能工程知识** | [knowledge_base/01_general_perf_docs/](knowledge_base/01_general_perf_docs/) | 8 篇附带学术/工程参考文献的通用性能分析文档（CPython 对象开销、堆与批处理盈亏平衡、空间索引与 NumPy 标量装箱、Amdahl/FFI 边界、并发粒度、缓存布局、IEEE-754 确定性与成对基准）；经正则扫描确认 **0 条靶场泄题** |
| **Layer 2：目标仓库 AST 源码切片** | [knowledge_base/02_repo_code_chunks/](knowledge_base/02_repo_code_chunks/) | 由 [scripts/build_code_rag.py](scripts/build_code_rag.py) 与 `perfagent.onboard` 按类/方法自动切片生成 |
| **Layer 3：动态失败经验记忆** | [knowledge_base/03_dynamic_memory/](knowledge_base/03_dynamic_memory/) | 每次 `/rollback` 触发拦截时自动沉淀的反模式教训卡片（已收录 4 张来自 Dify 真实实测的失败卡片，包括 1-ULP 浮点漂移与网格层漂移案例） |
| **可选迁移案例（严格隔离）** | [knowledge_base/04_prior_case_study_coreorder.md](knowledge_base/04_prior_case_study_coreorder.md) | 原 CoreOrder“一正三反”实证总结，盲测 PAMS 时**不入库**，仅用于展示跨项目知识迁移 |

---

## 仓库目录结构

```text
ABM-PerfAgent/
├── perfagent/                  # 确定性核心引擎：沙箱、4-Phase 剖析器、通用 auto_harness、AST 自动接入、5 大熔断器、FastAPI 服务
├── targets/                    # 声明式靶场契约（pams.yaml、mesa.yaml，以及零样板自动生成的 wolf_sheep.yaml、schelling.yaml）
├── benchmarks/
│   ├── pams_abm/               # 金融市场 PAMS 靶场、逐交易步校验器与跨种子多进程 sweep
│   ├── mesa_abm/               # 官方 Mesa 3.5.4 SugarscapeG1mt 经济靶场与逐帧双随机流校验器
│   ├── onboarded_wolf_sheep/   # 零样板自动接入的官方 Mesa WolfSheep（0 行手写测试床）
│   └── onboarded_schelling/    # Dify 一句自然语言自动接入的官方 Mesa Schelling（0 行手写测试床）
├── knowledge_base/             # 三层零泄题 RAG 知识库与真实动态记忆卡片
├── dify/                       # Dify Cloud 7 工具 OpenAPI 3.0.3 Schema、Agent 系统提示词、Workflow DSL 与 5 分钟上手指南
├── scripts/                    # 第二层 RAG 代码 AST 切片生成脚本
├── tests/                      # 12 项全链路自动化测试（GitHub Actions Ubuntu + Windows 本地双绿）
└── vendor/pams/                # 锁定版本的上游 PAMS 0.3.0 Git 子模块（只读受保护基线）
```

---

## 快速开始

```powershell
# 1. 拉取锁定的 PAMS 上游子模块并安装依赖
git submodule update --init --depth 1 vendor/pams
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --only-binary=:all: -r requirements.txt

# 2. 运行全部 12 项端到端测试（多领域 ABM、5 大硬终止规则、零样板自动接入）
$env:PYTHONPATH = ".;vendor/pams"
.\.venv\Scripts\python.exe -m pytest tests/ -v

# 3. 启动本地 FastAPI 确定性引擎，供 Dify Cloud 通过 Cloudflare Tunnel 调用
$env:PERFAGENT_API_KEY = "perfagent-dev-key"
.\.venv\Scripts\python.exe -m uvicorn perfagent.server:app --host 127.0.0.1 --port 8000
```

完整的 Dify Cloud 配置教程、7 工具 OpenAPI 导入方式与推荐测试指令，请查看中文指南：[dify/DIFY_CLOUD_SETUP_GUIDE.md](dify/DIFY_CLOUD_SETUP_GUIDE.md)。

---

## 开源协议与致谢

本项目基于 [Eclipse Public License 1.0 (EPL-1.0)](LICENSE) 协议开源。完整上游引用与致谢（包括 **CoreOrder**、**PAMS** 与 **Project Mesa**）请参阅 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
