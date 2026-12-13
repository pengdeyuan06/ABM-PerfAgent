# Dify Cloud (`cloud.dify.ai`) 零基础 5 分钟上手指南

> **架构定位说明**：Dify Cloud + Cloudflare Tunnel 仅作为**零门槛可视化编排控制面**，便于开源社区与课堂演示 5 分钟复现；核心确定性引擎（`perfagent/`）100% 本地独立运行，内网或生产环境可直接切换本地 Docker Dify、LangGraph 或封装为本地 stdio MCP Server，无需公网隧道。

---

## 第 1 步：启动本地 ABM-PerfAgent 确定性引擎（2 条命令）

打开 **终端 1**（PowerShell），启动本地 FastAPI 确定性引擎（8000 端口；**公网暴露前强烈建议替换为高熵密钥**，并可设置 `$env:PERFAGENT_STRICT_AUTH = "1"` 启用强鉴权检查）：

```powershell
cd "<你的 ABM-PerfAgent 仓库目录>"
$env:PERFAGENT_API_KEY = "replace-with-your-strong-random-key"
$env:PERFAGENT_STRICT_AUTH = "1"
.\.venv\Scripts\python.exe -m uvicorn perfagent.server:app --host 127.0.0.1 --port 8000
```

> 可选：若希望每次 `/rollback` 生成的 Layer-3 失败记忆卡**同时自动同步到 Dify Cloud 知识库**，可额外配置 `$env:DIFY_DATASET_API_KEY` 与 `$env:DIFY_DATASET_ID`；即使不配置，Agent 也可通过 `start_session` 自动注入的 `recent_lessons` 与 `query_lessons` 工具实现 **0 延迟本地实时闭环**。

验证本机就绪：浏览器打开 `http://127.0.0.1:8000/health`，看到 `"status": "ok"` 与可用靶场列表即可。

打开 **终端 2**（PowerShell），用 Cloudflare 临时隧道将本地端口暴露给云端 Dify（演示完按 `Ctrl+C` 即销毁）：

```powershell
# 如果尚未安装 cloudflared，先跑一次：winget install Cloudflare.cloudflared
cloudflared tunnel --url http://127.0.0.1:8000
```

终端会打印一个临时地址，形如：`https://xxxx-xxxx.trycloudflare.com`（记为 `HARNESS_URL`）。

---

## 第 2 步：在 `cloud.dify.ai` 配置模型供应商（2 分钟）

1. 登录 `https://cloud.dify.ai`。
2. 点右上角头像 → **设置（Settings）→ 模型供应商（Model Provider）**。
3. 安装 **Google**（Gemini）插件并粘贴你的 **Google AI Studio API Key**。
4. 推荐模型选择策略：
   - **免费联调 / 轻模型对照**：Flash 系列（如实测中的 `Gemini 3.5 Flash` 或 `gemini-2.5-flash`）；
   - **高质量正式出数**：强推理模型（如实测中的 `Gemini 4 Neon` 或 `gemini-2.5-pro`）；
   - **Embedding 模型**：Google 官方 Embedding 模型（如 `gemini-embedding-001`）。

---

## 第 3 步：上传「三层零泄题 ABM RAG 知识库」（2 分钟）

1. 点顶部 **知识库（Knowledge）→ 创建知识库**，命名为 `ABM-PerfAgent-KB`。
2. **批量上传** `knowledge_base/` 下的 Markdown 文件：
   - `knowledge_base/01_general_perf_docs/` 全部 **8 篇纯通用性能工程分析文档**（经词法与概念级零泄题审计，不含任何具体靶场或框架私有符号）；
   - （可选）`knowledge_base/02_repo_code_chunks/` 下的 AST 源码切片（现已按 `## Symbol:` 对齐切块并保留 import / 父类 / 装饰器；Agent 模式亦可直接调用 `read_source` 工具精确读取任意符号）；
   - `knowledge_base/03_dynamic_memory/README.md` 与历史教训卡（新生成的卡片已由 `start_session` + `query_lessons` 工具实时闭合，无需手工重复上传）。
3. 切块设置选「高质量索引（High Quality）+ 混合检索（Hybrid Search）」，分段标识符按 `## `，点「保存并处理」等待索引可用。

---

## 方式一（强烈推荐！）：Dify **Agent 自主多轮闭环模式**（9 大标准化工具 + 5 大硬熔断）

相比固定流程图，**Agent 模式**能让模型自主规划、实时读取源码与 Layer-3 教训、失败后定位 1-ULP / 坐标级反例并自纠，同时被后端状态机严格锁死在 **5 大硬终止条件** 内：

1. **导入自定义工具（2 分钟）**：
   - 点顶部 **工具（Tools）→ 自定义（Custom）→ 创建自定义工具**，命名为 `ABM-PerfAgent-Tools`；
   - 打开本地 [dify/openapi_tools.json](openapi_tools.json)，将第 10 行的 `https://REPLACE_WITH_YOUR_TUNNEL.trycloudflare.com` 替换为你的真实 `cloudflared` 地址，全文复制粘贴进 Schema 框；
   - 鉴权方式选 **API Key → 自定义 Header**，Header 名填 `X-API-Key`，值填你的 `PERFAGENT_API_KEY`，点保存（立刻看到 **9 个标准化工具**：`onboard_abm`、`start_session`、`profile_abm`、`read_source`、`query_lessons`、`apply_and_verify`、`run_benchmark`、`accept_patch`、`rollback_patch`）。
2. **创建 Agent 应用（1 分钟）**：
   - 点 **工作室 → 创建空白应用 → Agent**，命名为 `ABM-PerfAgent (Autonomous Loop)`；
   - **提示词**：复制 [dify/agent_system_prompt.md](agent_system_prompt.md) 中的英文 System Prompt；
   - **知识库**：添加 `ABM-PerfAgent-KB`；
   - **工具**：勾选全部 **9 个** `ABM-PerfAgent-Tools`；
   - **右上角 Agent 设置**：策略选 **`Function Calling`**，**最大迭代次数设为 `15`**（与后端 5 大硬终止条件形成双层保险）。
3. **推荐实测指令（与 README 净化 RAG 盲测口径完全一致；在线联调用轻负载防 Cloudflare 100s 超时，本地高负载终审可运行 `scripts/run_formal_benchmark.py`）**：
   - **金融市场 `pams`**（净化 RAG 盲测：在线 36 步强模型 `4.89×` / Flash `4.92×`；本地 72 步高负载终审强模型 **`8.57×`** / Flash **`7.92×`** vs CoreOrder 单点 `3.02×`）：
     `请优化 target="pams"，严格保证逐交易步与 PRNG 确定性，目标加速 3.5x，最多尝试 3 轮，连续失败 2 次自动停止。补丁需保持参数通用，最终调用 accept_patch(promote_to_workspace=false) 归档。`
   - **空间经济 `mesa`**（净化 RAG 盲测：在线 50 步强模型 `2.45×`；本地 350 步高负载终审 **`2.48×`**，0 私有 API 警告）：
     `请优化 target="mesa"（官方 SugarscapeG1mt），严格保证全部交易、网格、DataCollector 与双随机流零漂移，目标加速 2.5x，最多尝试 3 轮，连续失败 2 次自动停止。补丁需保持参数通用，最终调用 accept_patch(promote_to_workspace=false) 归档。`
   - **零样板生态学 `wolf_sheep`**（0 行代码接入；在线 80 步强模型 `2.02×`；本地 80×80 / 120 步高负载终审 **`1.73×`**，0 灭绝，0 私有 API 警告）：
     `请优化已自动接入的 target="wolf_sheep"，严格保证全状态、DataCollector 与双随机流 100% 一致，目标加速 2.5x，最多尝试 3 轮，连续失败 2 次自动停止。补丁需保持参数通用，最终调用 accept_patch(promote_to_workspace=false) 归档。`
   - **零样板社会学 `schelling`**（0 行代码接入；在线 60×60 满 60 步强模型 `1.77×`；本地 100×100 满 60 步高负载终审 **`1.88×`**，0 私有 API 警告）：
     `请优化已自动接入的 target="schelling"，严格保证全状态、DataCollector（含 agent_reporters）与双随机流 100% 一致，目标加速 2.5x，最多尝试 3 轮，连续失败 2 次自动停止。补丁需保持参数通用，最终调用 accept_patch(promote_to_workspace=false) 归档。`

---

## 方式二：Dify 固定工作流模式（单轮受控流水线 DSL）

适合需要固定节点可视化审阅的演示场景：直接点 **工作室（Studio）→ 导入 DSL 文件**，选择 [dify/abm_perfagent_workflow.yml](abm_perfagent_workflow.yml)，在环境变量中填入 `HARNESS_URL` 与 `HARNESS_API_KEY`，并在第 3 步知识检索节点绑定 `ABM-PerfAgent-KB` 即可运行。

> **技术细节**：新版 Workflow DSL 已接入 `/session/start`（同步注入 Layer-3 历史教训）、向下游透传 `editable_sources` 与 `hypothesis`，并在所有 IF/ELSE 分支前增加 Python `json.loads()` 严格布尔解析节点，彻底免疫 FastAPI 紧凑 JSON（`{"passed":true}` 无空格）导致的字符串匹配失效问题。
