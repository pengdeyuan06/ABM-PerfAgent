# Dify Cloud (`cloud.dify.ai`) 零基础 5 分钟上手指南

本指南带你用 **免费 Dify Cloud + Google AI Studio 免费额度 (`gemini-2.5-flash`)** 把整个 **ABM-PerfAgent** 跑通；等联调彻底跑顺后，最后一步只需把 LLM 节点一键切到强模型（如 `gemini-2.5-pro`）即可产出最高质量最终结果。

---

## 第 1 步：启动本地 ABM-PerfAgent 工具服务（2 条命令）

打开 **终端 1**（PowerShell），启动本地 FastAPI 确定性引擎（8000 端口）：

```powershell
cd "C:\Users\pengdeyuan\Desktop\大学\大二\计组\project\agent"
$env:PERFAGENT_API_KEY = "perfagent-dev-key"
.\.venv\Scripts\python.exe -m uvicorn perfagent.server:app --host 127.0.0.1 --port 8000
```

验证本机就绪：浏览器打开 `http://127.0.0.1:8000/health`，看到 `"status": "ok"` 和 `["mesa", "pams"]` 即可。

打开 **终端 2**（PowerShell），用 Cloudflare 免费临时隧道把它暴露给云端 Dify（无需注册账号，演示完按 `Ctrl+C` 即销毁）：

```powershell
# 如果尚未安装 cloudflared，先跑一次：winget install Cloudflare.cloudflared
cloudflared tunnel --url http://127.0.0.1:8000
```

终端会打印一个临时地址，形如：`https://xxxx-xxxx.trycloudflare.com`（记为 `HARNESS_URL`）。

---

## 第 2 步：在 `cloud.dify.ai` 配置 Gemini AI Studio 免费模型（2 分钟）

1. 登录 `https://cloud.dify.ai`。
2. 点右上角头像 → **设置（Settings）→ 模型供应商（Model Provider）**。
3. 找到 **Google**（Gemini）插件 → 点安装并粘贴你的 **Google AI Studio API Key**。
4. 在「系统模型设置」里：
   - **推理模型**：联调阶段选 `gemini-2.5-flash`（免费额度大方、速度快）；**最后出正式报告和演示截图时切到 `gemini-2.5-pro`**！
   - **Embedding 模型**：选择 Google 自带的 Embedding 模型（如 `text-embedding-004` / `gemini-embedding-001`）。

---

## 第 3 步：上传「三层不作弊 ABM RAG 知识库」（2 分钟）

1. 点顶部 **知识库（Knowledge）→ 创建知识库**，命名为 `ABM-PerfAgent-KB`。
2. **一次性批量上传** `knowledge_base/` 下的 Markdown 文件（总共 11 个文件，远低于免费版 50 份上限，避免频繁单传触发频控）：
   - `knowledge_base/01_general_perf_docs/` 全部 **8 篇深度性能工程分析文档**（剖析症状 → 定量成本/拐点模型 → 负优化边界 → 安全重构模式 → 确定性不变量，**零剧透**）；
   - `knowledge_base/02_repo_code_chunks/pams_code_chunks.md` 与 `mesa_code_chunks.md`（AST 自动切片的真实官方源码）；
   - `knowledge_base/03_dynamic_memory/README.md`（以及后续 `/rollback` 自动生成的失败教训卡）。
3. 切块设置选「高质量索引（High Quality）+ 混合检索（Hybrid Search）」，分段标识符按 `## ` 或默认 600–800 tokens，点「保存并处理」等索引变为「可用」。

---

## 第 4 步：在 Dify 搭建 / 导入工作流（Workflow）

你可以直接点 **工作室（Studio）→ 导入 DSL 文件**，选择 `dify/abm_perfagent_workflow.yml`（如遇 Dify 云端版本字段微调，也可按下面 9 个节点 3 分钟手动连完，反而更熟！）：

1. **开始（Start）** — 输入变量：
   - `target`（下拉选项：`pams` / `mesa`）
   - `goal`（默认：`在不破坏逐仿真步确定性与PRNG状态的前提下压缩运行耗时`）
   - `harness_url`（填入终端 2 生成的 `https://xxxx.trycloudflare.com`）
2. **HTTP 请求 1（`http_profile`）**：
   - `POST {{#start.harness_url#}}/profile`
   - Header: `X-API-Key: perfagent-dev-key`，`Content-Type: application/json`
   - Body (JSON): `{"target": "{{#start.target#}}", "top_k": 10}`
3. **知识检索（`rag_retrieve`）**：
   - 查询变量：`{{#http_profile.body#}}`
   - 绑定知识库：`ABM-PerfAgent-KB`，Top-K = `5`
4. **LLM 1（`llm_diagnose` — 诊断与 Amdahl 规划）**：
   - 模型：调试用 `gemini-2.5-flash`（正式出结果换 `gemini-2.5-pro`）
   - 粘贴 `dify/prompts.md` 中的 **Prompt 1**
5. **条件分支 1（Amdahl 门卫）**：
   - 如果 `llm_diagnose.text` 包含 `"should_optimize": true` → 继续；否则直接结束并输出“无需盲目优化”的 Amdahl 报告。
6. **LLM 2（`llm_patch` — 最小补丁生成器）**：
   - 粘贴 `dify/prompts.md` 中的 **Prompt 2**，直接输出符合 `/apply_and_verify` 格式的 JSON。
7. **HTTP 请求 2（`http_verify` — 隔离沙盒 + 蝴蝶效应门禁）**：
   - `POST {{#start.harness_url#}}/apply_and_verify`
   - Header: `X-API-Key: perfagent-dev-key`，`Content-Type: application/json`
   - Body (raw): `{{#llm_patch.text#}}`
8. **条件分支 2（蝴蝶效应红绿灯）**：
   - 如果 `http_verify.body` 包含 `"passed": true` → 调用 **HTTP 请求 3（`POST /benchmark` 配对测速）** → 再按 `"should_accept": true` 分别走 **HTTP `/accept`**（绿灯）或 **HTTP `/rollback`**（红灯负优化）；
   - 如果 `"passed": false` → 直接走 **HTTP `/rollback`**（红灯确定性失败，自动生成 Layer-3 失败教训卡）！
9. **LLM 3（`llm_report` — 审计战报与反思）**：
   - 粘贴 `dify/prompts.md` 中的 **Prompt 3**，输出最终带真实数字、置信区间与 PR 说明的 Markdown 报告！

---

## 第 5 步：免费联调 → 强模型出最终结果（推荐节奏）

1. **免费联调阶段（`gemini-2.5-flash`）**：
   - 先用 `target = mesa` 和 `target = pams` 各跑通 1 次，确认 Dify 的 3 个 HTTP 节点、RAG 召回、IF/ELSE 红绿灯全部畅通；
2. **正式采数与炫技阶段（一键切换强模型 `gemini-2.5-pro`）**：
   - 把 `llm_diagnose` 和 `llm_patch` 切到强模型，依次跑出 4 组完整实验记录和截图用于 PPT 汇报：
     - **实验 1（PAMS 深度靶场）**：发现 95.0% 环境热点 → 增量堆 + 过期单 $O(m \cdot n) \to O(n)$ → 100% 确定性通过（4.91×，Gemini 4 Neon 1 轮触发 `STOP_GOAL_ACHIEVED`）+ 跨种子多进程 `sweep.py`；
     - **实验 2（官方 Mesa 3.5.4 `SugarscapeG1mt` 泛化靶场）**：**不改一行工作流代码**，只把 `target` 从 `pams` 切到 `mesa` → 自动发现 `Trader.move` / `PropertyLayer` 标量装箱热点 → 100% 确定性通过（1.41×，真实抓出 1-ULP 浮点漂移 & 网格层漂移并自动回滚自纠）；
     - **实验 3（零样板自动接入 `onboard_abm`）**：一句自然语言零代码接入未见过的 `mesa.examples.basic.schelling`（2.01×，1 轮通关）或 `mesa.examples.advanced.wolf_sheep`（1.31×）；
     - **实验 4（Prompt + RAG + 模型对比 & 红灯拦截）**：对比轻模型（3.5 Flash）vs 强模型（Gemini 4 Neon），展示自动走红灯回滚并生成 Layer-3 失败记忆卡！

---

## 方式二（强烈推荐展示！）：Dify **Agent 自主多轮循环模式**（带 5 大硬终止条件）

相比上面的单轮固定流程图（Workflow），**Agent 模式**能让 Gemini 自主决定调用哪个工具、报错后自动反思并自我修复再试第 2 轮，同时被后端熔断器严格锁死在 **5 大终止条件** 内（绝不死循环、绝不烧爆额度）：

1. **导入自定义工具（2 分钟）**：
   - 点顶部 **工具（Tools）→ 自定义（Custom）→ 创建自定义工具**，命名为 `ABM-PerfAgent-Tools`；
   - 打开本地 [dify/openapi_tools.json](openapi_tools.json)，把第 9 行的 `https://REPLACE_WITH_YOUR_TUNNEL.trycloudflare.com` 换成你终端 2 跑出来的真实 `cloudflared` 地址，全文复制粘贴进 Schema 框；
   - 鉴权方式选 **API Key → 自定义 Header**，Header 名填 `X-API-Key`，值填 `perfagent-dev-key`，点保存（立刻看到 7 个工具：`onboard_abm`、`start_session`、`profile_abm`、`apply_and_verify`、`run_benchmark`、`accept_patch`、`rollback_patch`）。
2. **创建 Agent 应用（1 分钟）**：
   - 点 **工作室 → 创建空白应用 → Agent**，命名为 `ABM-PerfAgent (Autonomous Loop)`；
   - **提示词**：复制 [dify/agent_system_prompt.md](agent_system_prompt.md) 里的英文 System Prompt；
   - **知识库**：添加 `ABM-PerfAgent-KB`；
   - **工具**：勾选全部 7 个 `ABM-PerfAgent-Tools`；
   - **右上角 Agent 设置**：策略选 **`Function Calling`**，**最大迭代次数设为 `15`**（与后端 5 大硬终止条件形成双层保险！）；
   - **模型**：联调用免费 Flash（如 `gemini-3.5-flash` / `gemini-2.5-flash`），最终出汇报数据与截图时一键切强模型（如 `gemini-4-neon` 思考档位设 `medium` 或 `gemini-2.5-pro`）。
3. **测试指令示例**：
   - 金融 ABM 靶场：`请优化 target="pams"，严格保证逐交易步与PRNG确定性，目标加速至少 2.0x，最多尝试 3 轮，连续失败 2 次自动停止。`
   - 官方 Mesa 靶场：`请优化 target="mesa"（官方 SugarscapeG1mt），严格保证50步全部交易与双随机流零漂移，目标加速至少 1.25x，最多尝试 3 轮。`
   - 零样板一键接入 + 优化新仓库：`请先调用 onboard_abm 一键接入 source="mesa.examples.basic.schelling"，target_name="schelling"，steps=60；确认 repeatability_check 通过后，立即优化 target="schelling"，目标加速至少 1.20x，最多尝试 3 轮，连续失败 2 次自动停止。`
