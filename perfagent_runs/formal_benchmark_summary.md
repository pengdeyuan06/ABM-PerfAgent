# ABM-PerfAgent Formal High-Load Multi-Seed Evaluation Report

- **Generated (UTC)**: `2026-12-13T06:54:18.639748+00:00`
- **Git SHA**: `956896c`
- **Environment**: Python `3.13.15` on `Windows-11-10.0.26300-SP0` (`32` logical CPUs)
- **Determinism Protocol**: `8` seeds (`[42, 43, 44, 45, 46, 47]` eval + `[101, 202]` holdout), dual isolated subprocesses, step-by-step `float.hex()` + PRNG
- **Benchmark Protocol**: `6` seeds × `3` paired alternating repeats = `18` pairs (`36` isolated trace-free subprocesses), Kalibera & Jones two-level hierarchical bootstrap 95% CI

## 1. Machine Noise-Floor Self-Check
- Target: high-load `schelling` (`Baseline vs Baseline`, 6 seeds × 3 repeats)
- Result: **`1.0004×`**, 95% CI **`[0.9842, 1.0148]`** (`hierarchical_bootstrap_95`), within `[0.985, 1.015]`: `False`

## 2. High-Load Baseline Profiler & Editable-Layer Attribution (for P8)
| Target | Baseline Sim (s) | Dominant Phase | Editable Share (%) | Editable Amdahl 4× | Editable Amdahl ∞ Ceiling |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `pams` | `12.677s` | `environment_state` | **`97.53%`** | `3.72×` | **`40.51×`** |
| `mesa` | `2.393s` | `agent_decision` | **`99.68%`** | `3.96×` | **`308.40×`** |
| `wolf_sheep` | `3.141s` | `other` | **`94.88%`** | `3.47×` | **`19.52×`** |
| `schelling` | `3.443s` | `environment_state` | **`99.92%`** | `3.99×` | **`1239.93×`** |

## 3. Candidate Evaluation Results (for P7 / P8 / README)
| Label | Target | 8-Seed Determinism | Base Median (s) | Cand Median (s) | Sim Speedup | 95% CI (`hierarchical_bootstrap_95`) | Editable Share | Amdahl ∞ | Patch SHA |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `pams_coreorder_single_point` | `pams` | 8/8 PASS | 3.6245 | 1.2169 | **3.02×** | [2.867, 3.183] | 97.5% | 40.51× | `cf18e4c55f3f0460` |
| `pams_light_flash` | `pams` | 8/8 PASS | 3.6925 | 0.4709 | **7.92×** | [7.586, 8.249] | 97.5% | 40.51× | `b02c5c0cc0142598` |
| `pams_strong_neon` | `pams` | 8/8 PASS | 4.0272 | 0.4807 | **8.57×** | [8.139, 9.044] | 97.5% | 40.51× | `768c705d0ca740e5` |
| `mesa_strong_neon_v1` | `mesa` | 8/8 PASS | 1.0517 | 0.4469 | **2.35×** | [2.309, 2.385] | 99.7% | 308.40× | `3d47b83a49630eb9` |
| `mesa_strong_neon_v2_public` | `mesa` | 8/8 PASS | 1.0235 | 0.4116 | **2.48×** | [2.428, 2.526] | 99.7% | 308.40× | `5b5c960278038a8d` |
| `wolf_sheep_strong_neon` | `wolf_sheep` | 8/8 PASS | 0.9003 | 0.5167 | **1.73×** | [1.688, 1.772] | 94.9% | 19.52× | `27b4d5d7912f6bdc` |
| `schelling_strong_neon` | `schelling` | 8/8 PASS | 1.1156 | 0.6008 | **1.88×** | [1.840, 1.928] | 99.9% | 1239.93× | `f740e66a1a9ca5f8` |

## 4. Cross-Seed Multiprocessing Sweep (High-Load PAMS, for P2 / P9)
- Runs: `12` independent simulations (`workers=4` vs serial)
- Serial wall time: `49.2871s` → Parallel wall time: `15.0836s` → **`3.268×`** speedup, bit-exact trajectories matched: **`12/12`**
