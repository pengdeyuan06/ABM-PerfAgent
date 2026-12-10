# 第三方开源组件、协议与致谢（Third-Party Notices）

**ABM-PerfAgent** 采用 Eclipse Public License 1.0（[LICENSE](LICENSE)）发布，并在尊重原始版权与许可证的前提下，基于以下开源项目构建与评测：

| 组件 | 在 ABM-PerfAgent 中的用途 | 上游来源 | 开源协议 |
| :--- | :--- | :--- | :--- |
| **CoreOrder**（上海财经大学 Parallel 团队） | 原始确定性 PAMS 性能优化研究与实证方法论基础（“一正三反”结论、成对基准协议、RNG-计算解耦） | https://github.com/DengJunxian/CoreOrder | EPL-1.0 |
| **PAMS 0.3.0** | 金融多智能体仿真靶场，通过锁定提交的 Git 子模块 `vendor/pams`（`6cd53810103780770c5b5d6ee0069ccab9f4b358`）作为只读基线，仅优化适配层 `benchmarks/pams_abm/adapter.py` | https://github.com/masanorihirano/pams | [EPL-1.0](licenses/PAMS-EPL-1.0.txt) |
| **Project Mesa 3.5.4** | 跨领域泛化与零样板自动接入靶场，包含官方 `SugarscapeG1mt`（经济）、`WolfSheep`（生态）与 `Schelling`（社会）示例模型 | https://github.com/projectmesa/mesa | Apache-2.0 |
| **FastAPI / Uvicorn / Pydantic / PyYAML / NumPy / SciPy / pytest** | 本地确定性 Harness HTTP 服务、Schema 校验、仿真数值计算与自动化测试套件 | PyPI（`requirements.txt`） | MIT / BSD-3-Clause / Apache-2.0 |
