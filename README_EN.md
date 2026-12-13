<div align="center">

# ABM-PerfAgent

**Autonomous Performance Optimization Harness & Deterministic Guardrails for Scientific Agent-Based Models**

*LLMs only propose edits — a local, tamper-resistant harness owns profiling, AST sandboxing, bit-exact verification, and statistical acceptance.*

<p>
  <a href="README.md"><img src="https://img.shields.io/badge/语言-简体中文-0F172A?style=for-the-badge" alt="简体中文"></a>
  <a href="README_EN.md"><img src="https://img.shields.io/badge/Language-English-2563EB?style=for-the-badge" alt="English"></a>
</p>

<p>
  <a href="https://github.com/pengdeyuan06/ABM-PerfAgent/actions"><img src="https://img.shields.io/github/actions/workflow/status/pengdeyuan06/ABM-PerfAgent/ci.yml?branch=main&label=CI%20Tests&style=flat-square" alt="CI Status"></a>
  <img src="https://img.shields.io/badge/Tests-23%20passed-10B981?style=flat-square" alt="23 Tests Passed">
  <img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/Zero--Leak%20RAG-8%20General%20Docs-8B5CF6?style=flat-square" alt="Zero-Leak RAG">
  <img src="https://img.shields.io/badge/Determinism-8--Seed%20Bit--Exact-06B6D4?style=flat-square" alt="8-Seed Bit-Exact">
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-EPL--1.0-F59E0B?style=flat-square" alt="License EPL-1.0"></a>
</p>

[Why ABM-PerfAgent?](#-why-abm-perfagent-10-second-overview) ·
[Benchmarks](#-audited-high-load-benchmark-results-zero-leak-rag-blind-runs) ·
[Five Hard Guardrails](#-five-unbypassable-local-guardrails) ·
[Quick Start](#-3-step-quick-start) ·
[Dify Setup Guide](dify/DIFY_CLOUD_SETUP_GUIDE.md)

</div>

---

## 💡 Why ABM-PerfAgent? (10-Second Overview)

Scientific Agent-Based Models (ABMs) built in Python (e.g., **PAMS**, **Project Mesa**) often take hours to run across multi-seed sweeps. Handing a simulation directly to a generic coding assistant (raw chat / IDE agent) repeatedly hits three failure modes:

1. **Blind edits & negative speedups**: Without call-site attribution, LLMs optimize `<1%` paths or blindly port small loops to C++ / intra-step threads where FFI and sync barriers slow everything down.
2. **Butterfly-effect drift**: Algebraically equivalent rewrites can shift IEEE-754 rounding by a single bit (1-ULP), diverging chaotic simulation trajectories within steps while passing tolerance tests.
3. **Unbounded thrashing & reward hacking**: Agents holding both code-edit and test-runner authority can loop indefinitely, corrupt the main repo, or weaken assertions.

**ABM-PerfAgent enforces strict separation of powers**: the LLM orchestrator (Dify Cloud / local Dify / MCP) only proposes surgical AST edits, while a **local deterministic engine (`perfagent/`)** independently executes profiling, isolation, bit-exact step-by-step verification, paired statistical benchmarking, and hard circuit-breakers.

| Dimension | Generic Coding Agent (Chat / IDE) | **ABM-PerfAgent** |
| :--- | :--- | :--- |
| **Bottleneck Attribution** | Guesswork or flat logs | **Simulation-only call-site attribution + Amdahl ceiling guard** |
| **Correctness Gate** | Smoke run / loose tolerances | **Dual isolated subprocesses, step-by-step `float.hex()` + dual PRNG** |
| **Timing Rigor** | Single noisy run (GC / thermal drift) | **Trace-free alternating paired runs + hierarchical bootstrap 95% CI** |
| **Safety & Termination** | Shared edit/test authority | **Zero-trust AST sandbox + 5 hard circuit-breakers + live failure memory** |
| **Onboarding New ABMs** | Hundreds of lines of custom harness | **`onboard_abm` static AST scan with 0 lines of boilerplate** |

```mermaid
flowchart LR
    U["Python ABM Repository"] --> O["1. Zero-Boilerplate Onboard<br/>onboard_abm (AST)"]
    O --> D["2. Pluggable Orchestrator<br/>Dify Agent + 8 Zero-Leak RAG Docs"]
    D --> P["3. Call-Site Attribution Profile<br/>profile_abm & read_source"]
    P --> D
    D --> V["4. AST Sandbox + Bit-Exact Gate<br/>apply_and_verify"]
    V -- "Drift / Violation" --> R["Rollback + Layer-3 Lesson Card<br/>rollback_patch → query_lessons"]
    R --> D
    V -- "100% Bit-Exact" --> B["5. Paired Benchmark + 95% CI<br/>run_benchmark"]
    B -- "CI Lower > 1.03x" --> A["Archive Full .patch + Hard Stop<br/>accept_patch"]
    B -- "No Gain / Regression" --> R
```

> **Origin**: Evolved from our Computer Organization course research project [CoreOrder](https://github.com/DengJunxian/CoreOrder) (Parallel Team, SUFE), turning hardware PMU empirical laws into a domain-agnostic, zero-boilerplate, auditable optimization harness.

---

## 🏆 Audited High-Load Benchmark Results (Zero-Leak RAG Blind Runs)

All candidate patches below were autonomously generated in **live Dify Cloud blind runs** using **only the 8 sanitized general performance docs** (zero target/framework spoilers, verified by `test_layer1_rag_zero_leak_audit`, starting from empty dynamic memory), then independently audited on unified **high-load contracts** ([targets/formal_highload/](targets/formal_highload/)) via [scripts/run_formal_benchmark.py](scripts/run_formal_benchmark.py):

* **8-Seed Bit-Exact Determinism**: Every patch passes **6 evaluation seeds (`[42..47]`) + 2 unseen holdout seeds (`[101, 202]`)** — **`56 / 56` trajectories 100% bit-identical**;
* **Hierarchical Statistical Timing**: **6 seeds × 3 alternating paired repeats** (36 isolated trace-free subprocesses per comparison) with **Kalibera & Jones two-level hierarchical bootstrap 95% CI** (machine noise-floor null check: **`1.0004× [0.984, 1.015]`**);
* **No Toy Workloads**: Post-optimization single-run simulation times all fall cleanly in **`0.41s–0.60s`** (well above OS timer & GC noise), with Schelling running full `60/60` steps and WolfSheep achieving `0/8` extinctions.

### 1. Same-Workload 4-Way Showdown: High-Load PAMS Financial Order Book (72 steps · 300 Agents · `tw=[12, 30]`)

| Candidate | 8-Seed Bit-Exact | Base → Cand Median | **Sim Speedup** | **95% CI (Hierarchical Bootstrap)** | Archived Patch |
| :--- | :---: | :---: | :---: | :---: | :---: |
| Upstream PAMS Baseline | — | `3.62–4.03s` | `1.00×` | Noise floor `[0.984, 1.015]` | — |
| **CoreOrder Manual Single-Point** (`_execution` only) | ✅ 8/8 | `3.625s → 1.217s` | **`3.02×`** | `[2.867, 3.183]` | [patch](perfagent_runs/formal_artifacts/pams_coreorder_single_point.patch) |
| **ABM-PerfAgent · Flash (Lightweight)** | ✅ 8/8 | `3.693s → 0.471s` | **`7.92×`** | `[7.586, 8.249]` | [patch](perfagent_runs/formal_artifacts/pams_light_flash.patch) |
| **ABM-PerfAgent · Gemini 4 Neon (Strong)** | ✅ 8/8 | `4.027s → 0.481s` | **`8.57×`** | **`[8.139, 9.044]`** | [patch](perfagent_runs/formal_artifacts/pams_strong_neon.patch) |

> **Key Takeaway**: Call-site attribution directly maps low-level `Order.__eq__` / `typing.cast` costs back to `_execution (65.3%)` and `_check_expired_orders (28.4%)`, lifting even lightweight **Flash** to **`7.92×`** (2.6× faster than manual single-point CoreOrder). **Gemini 4 Neon** adds an adaptive heap-restore threshold and $O(\log N)$ swap-and-sift cancellation to reach **`8.57×`**.

### 2. Cross-Domain Generalization: 4 Scientific Disciplines (Zero Engine Edits, Gemini 4 Neon)

| Domain / Upstream Framework | High-Load Workload | Onboarding Cost | 8-Seed Bit-Exact | Base → Cand | **Sim Speedup** | **95% CI** | Private-API Warnings | Archived Patch |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Finance · PAMS 0.3.0** | 72 steps / 300 agents | Custom contract | ✅ 8/8 | `4.027s → 0.481s` | **`8.57×`** | `[8.139, 9.044]` | 1 (`_sift*`) | [patch](perfagent_runs/formal_artifacts/pams_strong_neon.patch) |
| **Spatial Econ · Mesa Sugarscape** | 50×50 / 200 traders / 350 steps | Custom contract | ✅ 8/8 | `1.024s → 0.412s` | **`2.48×`** | `[2.428, 2.526]` | **0** | [patch](perfagent_runs/formal_artifacts/mesa_strong_neon_v2_public.patch) |
| **Sociology · Mesa Schelling** | 100×100 / full 60 steps | **0 lines (`onboard_abm`)** | ✅ 8/8 | `1.116s → 0.601s` | **`1.88×`** | `[1.840, 1.928]` | **0** | [patch](perfagent_runs/formal_artifacts/schelling_strong_neon.patch) |
| **Ecology · Mesa WolfSheep** | 80×80 / 1400 sheep, 105 wolves / 120 steps | **0 lines (`onboard_abm`)** | ✅ 8/8 | `0.900s → 0.517s` | **`1.73×`** | `[1.688, 1.772]` | **0** | [patch](perfagent_runs/formal_artifacts/wolf_sheep_strong_neon.patch) |

> **Why do speedups vary across domains?** PAMS contains an $O(N^2)$ order-book degradation (eliminating ~88% of CPU work → `8.57×`). In contrast, the three Mesa spatial ABMs operate on fixed local neighborhoods; once redundant wrapper/scan overhead is removed, the remaining `0.41–0.60s` resides in protected Mesa framework primitives (`Cell`, `AgentSet`, `DataCollector`) and irreducible bit-exact PRNG / IEEE-754 operations.
>
> **Dual-Granularity Parallelism Proof**: Instead of fine-grained intra-step multithreading (which regressed in CoreOrder), [sweep.py](benchmarks/pams_abm/sweep.py) lifts concurrency to lock-free cross-seed multiprocessing — delivering an additional **`3.27×`** speedup on high-load PAMS (`49.29s → 15.08s`, **`12/12`** bit-exact trajectories).
>
> 📄 Full auditable JSON & Markdown reports: [formal_benchmark_report.json](perfagent_runs/formal_benchmark_report.json) | [formal_benchmark_summary.md](perfagent_runs/formal_benchmark_summary.md)

---

## 🛡️ Five Unbypassable Local Guardrails

1. **Zero-Boilerplate Onboarding ([onboard.py](perfagent/onboard.py) + [auto_harness.py](perfagent/auto_harness.py))** — Zero-execution AST scanning auto-generates target contracts and runs isolated baseline repeatability self-checks for installed packages or local Python scripts.
2. **Simulation-Only Call-Site Attribution ([profiler.py](perfagent/profiler.py))** — Wraps only the simulation loop with `cProfile` and back-propagates callee self-time to editable call sites (`editable_hotspots`) alongside Amdahl ceilings.
3. **3-Layer Zero-Leak RAG + Live Failure Memory ([knowledge_base/](knowledge_base/) & [ledger.py](perfagent/ledger.py))** — Layer 1 contains 8 purely general performance-engineering docs (automated zero-leak audit); Layer 2 provides `## Symbol:` code chunks & `read_source`; Layer 3 emits live rollback lesson cards injected via `start_session` & `query_lessons`.
4. **Process-Isolated Bit-Exact Gate & Stratified Stats ([verifier.py](perfagent/verifier.py) & [benchmark.py](perfagent/benchmark.py))** — Runs reference and candidate in two separate subprocesses with nonce-authenticated IPC, checking every step's `float.hex()`, `__slots__` attrs, grids, `DataCollector._agent_records`, and Python + NumPy PRNG states with `ulp_distance` diagnostics; decoupled timing uses Kalibera & Jones hierarchical bootstrap ($S \ge 6$) or exact paired Student-$t$ ($2 \le S < 6$).
5. **Zero-Trust AST Sandbox & 5 Hard Circuit-Breakers ([sandbox.py](perfagent/sandbox.py) & [session.py](perfagent/session.py))** — Enforces `editable_paths` / `protected_paths`, blocks forbidden new imports (`os`, `sys`, `subprocess`, `inspect`, etc.), verifies read-only overlay integrity at runtime, and enforces `STOP_GOAL_ACHIEVED`, `STOP_CONSECUTIVE_FAILURES`, `STOP_MAX_ATTEMPTS`, `STOP_AMDAHL_CEILING`, and `STOP_ANTI_CHEAT`.

<details>
<summary><b>📌 Expand: Four Real-World Red-Light Interceptions & Self-Repairs</b></summary>

1. **1-ULP IEEE-754 Rounding Catch** ([lesson_mesa-b93dd001.md](knowledge_base/03_dynamic_memory/lesson_mesa-b93dd001.md)): Algebraically refactoring `(spice/m_sp)/(sugar/m_s)` into `(spice/sugar)*ratio` passed tolerance checks but was caught at **Step 1** via `float.hex()` (`0x1.fe3b3ee142310p-2` vs `0x1.fe3b3ee142311p-2`, exact **1-ULP** drift) → rolled back → self-repaired next turn.
2. **AST Anti-Cheat Block (`STOP_ANTI_CHEAT`)**: Candidate patch introducing `import inspect` in `schelling` was blocked prior to execution with immediate zero-tolerance session termination.
3. **`DataCollector._agent_records` & Public Field Leak Catch**: Even when macro metrics, grids, and dual PRNGs matched 100%, the universal verifier caught subtle `_agent_records` drift and public attribute leakage (`captured_agent_fields`) at Step 1, driving Layer-3 memory self-repair.
4. **Zero-Gain Statistical Rejection (`REJECT_NO_GAIN`)**: Bit-exact candidate measuring `1.014×` (`95% CI [0.992, 1.037]`) was rejected by the `CI lower > 1.03×` gate.

</details>

---

## 🚀 3-Step Quick Start

### Step 1: Install Dependencies & Run All 23 Tests

```bash
git submodule update --init --depth 1 vendor/pams
python -m venv .venv
# Windows PowerShell: .\.venv\Scripts\python.exe -m pip install --only-binary=:all: -r requirements.txt
# Linux/macOS:        ./.venv/bin/python -m pip install --only-binary=:all: -r requirements.txt

PYTHONPATH=".:vendor/pams" pytest tests/ -v
```

### Step 2: Onboard Any New ABM or Reproduce Formal High-Load Benchmarks

```bash
# Zero-boilerplate onboarding of an installed ABM package or local script
python -P -m perfagent.onboard --source mesa.examples.advanced.wolf_sheep --name wolf_sheep --steps 80 --overwrite

# Reproduce preflight check (machine noise floor + 4 baseline profilers + CoreOrder control + cross-seed sweep)
python -P scripts/run_formal_benchmark.py --mode preflight
```

### Step 3: Start the Local Deterministic Engine & Connect Dify Cloud

```bash
export PERFAGENT_API_KEY="replace-with-strong-random-key"
export PERFAGENT_STRICT_AUTH="1"
uvicorn perfagent.server:app --host 127.0.0.1 --port 8000
```

See [dify/DIFY_CLOUD_SETUP_GUIDE.md](dify/DIFY_CLOUD_SETUP_GUIDE.md) for the complete 9-tool Dify Cloud / self-hosted setup guide.

<details>
<summary><b>📂 Expand: Repository Structure</b></summary>

```text
ABM-PerfAgent/
├── perfagent/                  # Local deterministic harness: AST sandbox, call-site profiler, auto_harness, onboard, stats benchmark, 5 circuit-breakers, FastAPI server
├── targets/                    # Declarative contracts (default light-load + formal_highload/ contracts)
├── benchmarks/
│   ├── pams_abm/               # Financial PAMS target, process-isolated verifier & cross-seed sweep.py
│   ├── mesa_abm/               # Official Mesa 3.5.4 SugarscapeG1mt target & verifier
│   ├── onboarded_wolf_sheep/   # Zero-boilerplate onboarded Mesa WolfSheep
│   └── onboarded_schelling/    # Zero-boilerplate onboarded Mesa Schelling
├── knowledge_base/             # 8 zero-leak general perf docs, AST code chunks & Layer-3 failure memory cards
├── dify/                       # 9-tool OpenAPI 3.0.3 schema, Agent prompt, strict-JSON Workflow DSL & setup guide
├── scripts/                    # AST code-chunk builder (build_code_rag.py) & formal high-load runner (run_formal_benchmark.py)
├── perfagent_runs/             # Audited formal reports (formal_benchmark_report.json/.md) & 7 full patches (formal_artifacts/)
├── tests/                      # 23 end-to-end tests (security/anti-cheat, FSM, determinism, stats CI, zero-leak audit, auto-onboard)
└── vendor/pams/                # Pinned upstream PAMS 0.3.0 git submodule (read-only protected baseline)
```

</details>

---

## 📜 License & Acknowledgments

Released under the [Eclipse Public License 1.0 (EPL-1.0)](LICENSE). See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for upstream attributions (**CoreOrder**, **PAMS**, **Project Mesa**).
