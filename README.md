# ABM-PerfAgent
**Autonomous Performance Optimization Agent with Deterministic Guardrails for Multi-Agent Simulations**

Built on empirical performance-engineering lessons from [CoreOrder](https://github.com/DengJunxian/CoreOrder), **ABM-PerfAgent** is a **contract-driven, repo-agnostic autonomous performance optimization Agent & Harness** tailored specifically to **Deterministic Agent-Based Models (ABMs)**, and integrated with **Dify Cloud** (both Workflow and Autonomous Multi-Turn Agent modes).

---

## Why ABM Optimization Differs from Generic Code Optimization

1. **Butterfly-Effect Determinism Gate (`perfagent/verifier.py`)**: Verifies step-by-step macro metrics, micro agent/event logs, full logical environment state (order books / 50×50 grids), and PRNG internal states—pinpointing the exact `first_divergence_step` upon any floating-point rounding or ordering drift.
2. **Simulation-Only ABM 4-Phase Profiler & Amdahl Guard (`perfagent/profiler.py`)**: Profiles strictly inside the simulation loop (excluding Python/NumPy/Mesa import noise), breaks time into `environment_state` / `agent_decision` / `scheduler_rng`, and blocks low-ROI C++/threading rewrites via Amdahl ceilings.
3. **ABM Dual-Level Parallelism (`benchmarks/pams_abm/sweep.py`)**: Avoids fine-grained intra-step barrier regressions while scaling Monte Carlo parameter sweeps via lock-free cross-seed multiprocessing (`10/10` exact trajectory match).
4. **Seed-Stratified Paired Benchmarking (`perfagent/benchmark.py`)**: Strictly separates trace verification from timing, runs alternating paired blocks per seed, and computes seed-level Bootstrap **95% confidence intervals**.
5. **5 Hard Termination Rules & Anti-Cheat Sandbox (`perfagent/session.py`, `perfagent/sandbox.py`)**: Enforces `STOP_GOAL_ACHIEVED`, `STOP_CONSECUTIVE_FAILURES` (2-strike `BLOCKED` rule), `STOP_MAX_ATTEMPTS`, `STOP_AMDAHL_CEILING`, and `STOP_ANTI_CHEAT`, with AST-level `symbol_edits` eliminating LLM indentation failures.

---

## Multi-Domain Open-Source ABM Targets (Zero Changes to Harness Code)

All results below were measured end-to-end under strict **Zero-Leakage RAG** (`knowledge_base/01_general_perf_docs/`, zero target spoilers) via **Dify Cloud + Local Deterministic Harness** (3 seeds × 3 alternating paired repeats, Bootstrap 95% CI):

| Domain / Target | Open-Source Framework | Custom Harness Code | 3.5 Flash | **Gemini 4 Neon** | Determinism Gate & Highlights |
| :--- | :--- | :---: | :---: | :---: | :--- |
| **Financial Market** (`pams`) | Upstream **PAMS 0.3.0** (`vendor/pams`, `6cd5381`) | Custom (`benchmarks/pams_abm`) | `1.37×` (`[1.329, 1.427]`, 3/3 turns) | **`4.91×`** (`[4.547, 5.161]`, **1/3 turns**) | 36/36 steps (154 trades, 3,694 expirations, PRNG); surpassed hand-written `4.67×` reference |
| **Spatial Economy** (`mesa`) | Official **Mesa 3.5.4 `SugarscapeG1mt`** | Custom (`benchmarks/mesa_abm`) | `1.21×` (`[1.180, 1.229]`, 3/3 turns) | **`1.41×`** (`[1.389, 1.433]`, **2/3 turns**) | 50/50 steps (3,925 trades, 50×50 grids, dual PRNGs); caught real **1-ULP IEEE-754 drift** & **grid bug** → auto-rollback → self-fixed |
| **Predator-Prey Ecology** (`wolf_sheep`) | Official **Mesa 3.5.4 `WolfSheep`** | **0 lines** (`POST /onboard`) | — | **`1.31×`** (`[1.300, 1.315]`, E2E verified) | 80/80 steps via universal bit-exact verifier; caught `1e-12` energy drift (`Wolf #1303`) |
| **Social Segregation** (`schelling`) | Official **Mesa 3.5.4 `Schelling`** | **0 lines** (Dify one-shot `onboard_abm`) | — | **`2.01×`** (`[1.934, 2.129]`, **1/3 turns**) | Unseen 4th domain onboarded & optimized in 1 Dify chat; cross-file incremental neighbor counts + exact IEEE-754 lookup table |

## Zero-Boilerplate Auto-Onboarding (`0` Lines of Runner/Verifier Code)

Onboard **any** local Python ABM script/repository or installed package in one command or one Dify tool call (`onboard_abm` → `POST /onboard`):

```powershell
# Onboard an unseen installed ABM package OR any local .py ABM script
.\.venv\Scripts\python.exe -P -m perfagent.onboard --source mesa.examples.advanced.wolf_sheep --name wolf_sheep --steps 80
```

`perfagent/onboard.py` statically inspects the repo via Python AST, stages editable files safely, emits `targets/<name>.yaml` wired to the universal `perfagent/auto_harness.py` (simulation-only `cProfile` + step-by-step bit-exact `float.hex()` & PRNG verifier), builds Layer-2 RAG AST code chunks, and runs an intrinsic **Baseline-vs-Baseline Repeatability Sanity Gate** before optimization starts.

---

## Repository Structure

```text
ABM-PerfAgent/
├── perfagent/              # Core deterministic harness, auto_harness, AST onboarder, FastAPI + 5 hard stop rules
├── targets/                # Declarative repo-agnostic ABM contracts (pams, mesa, auto-onboarded wolf_sheep & schelling)
├── benchmarks/
│   ├── pams_abm/           # Financial ABM target, step-by-step verifier & cross-seed sweep
│   ├── mesa_abm/           # Official Mesa 3.5.4 SugarscapeG1mt target & step-by-step verifier
│   ├── onboarded_wolf_sheep/ # Zero-boilerplate auto-onboarded official Mesa WolfSheep (0 lines custom harness)
│   └── onboarded_schelling/  # Zero-boilerplate Dify one-shot auto-onboarded official Mesa Schelling (0 lines custom harness)
├── knowledge_base/
│   ├── 01_general_perf_docs/   # 8 zero-leak general performance-engineering docs w/ academic references
│   ├── 02_repo_code_chunks/    # Auto-generated AST-sliced source chunks
│   ├── 03_dynamic_memory/      # Real Layer-3 failure lesson cards emitted from live Dify runs
│   └── 04_prior_case_study_coreorder.md # Isolated optional cross-project transfer study (kept out of blind PAMS RAG)
├── dify/                   # Dify Cloud Workflow DSL, 7-tool OpenAPI 3.0.3 schema, Prompts & Setup Guide
├── scripts/                # AST code chunk generator for Layer-2 RAG
├── tests/                  # 12 end-to-end tests (multi-ABM, 5-rule guard, zero-boilerplate auto-onboarding)
└── vendor/pams/            # Locked upstream PAMS 0.3.0 submodule (read-only protected baseline)
```

---

## Quick Start

```powershell
git submodule update --init --depth 1 vendor/pams
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --only-binary=:all: -r requirements.txt

# Run all 10 end-to-end & termination-guard tests
$env:PYTHONPATH = ".;vendor/pams"
.\.venv\Scripts\python.exe -m pytest tests/ -v

# Start the local FastAPI harness for Dify Cloud
$env:PERFAGENT_API_KEY = "perfagent-dev-key"
.\.venv\Scripts\python.exe -m uvicorn perfagent.server:app --host 127.0.0.1 --port 8000
```

See [dify/DIFY_CLOUD_SETUP_GUIDE.md](dify/DIFY_CLOUD_SETUP_GUIDE.md) for connecting `cloud.dify.ai` (Workflow mode & Autonomous Multi-Turn Agent mode via [dify/openapi_tools.json](dify/openapi_tools.json)).

## License & Attribution
Distributed under [EPL-1.0](LICENSE). See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for full upstream attributions to **CoreOrder**, **PAMS**, and **Project Mesa**.
