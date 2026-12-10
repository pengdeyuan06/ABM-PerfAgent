# Third-Party Sources, Licenses & Attribution

**ABM-PerfAgent** is distributed under the Eclipse Public License 1.0 ([LICENSE](LICENSE)) and builds upon the following open-source projects, each retaining its original license and copyright notices:

| Component | Usage in ABM-PerfAgent | Upstream Reference | License |
| :--- | :--- | :--- | :--- |
| **CoreOrder** (Parallel Team, SUFE) | Original deterministic PAMS research & empirical architecture baseline ("一正三反" findings, paired benchmarking protocol, RNG–compute decoupling) | https://github.com/DengJunxian/CoreOrder | EPL-1.0 |
| **PAMS 0.3.0** | Financial Multi-Agent Simulation target via locked Git submodule `vendor/pams` (`6cd53810103780770c5b5d6ee0069ccab9f4b358`) and editable subclass adapter `benchmarks/pams_abm/adapter.py` | https://github.com/masanorihirano/pams | [EPL-1.0](licenses/PAMS-EPL-1.0.txt) |
| **Project Mesa 3.5.4** | General Spatial Economic ABM generalization target using official `mesa.examples.advanced.sugarscape_g1mt` (`SugarscapeG1mt` & `Trader`) as both read-only reference and verbatim editable baseline `benchmarks/mesa_abm/model.py` | https://github.com/projectmesa/mesa | Apache-2.0 |
| **FastAPI / Uvicorn / Pydantic / PyYAML / NumPy / SciPy / pytest** | Local deterministic harness HTTP API, schema validation, simulation math, and automated tests | PyPI wheels (`requirements.txt`) | MIT / BSD-3-Clause / Apache-2.0 |
