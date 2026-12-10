# 动态失败记忆库（Layer 3 Episodic Memory RAG）

本目录存放由 `perfagent/ledger.py` 在每次补丁被拦截回滚（`/rollback`）时**自动生成的反模式与失败教训卡片**，覆盖以下三类红灯门禁：

- **确定性 / 蝴蝶效应拦截（`REJECT_DETERMINISM`）**：记录精确的 `first_divergence_step`、分歧通道（`expirations`、`sugar_grid_sha256`、`agents_state`、`rng_state` 等）及最小反例 diff。
- **成对测速回归 / 无收益拦截（`REJECT_REGRESSION` / `REJECT_NO_GAIN`）**：记录实测加速比与 95% Bootstrap 置信区间，防止重复尝试无效微调。
- **防作弊越权拦截（`REJECT_ANTI_CHEAT`）**：记录被阻断的受保护路径修改企图。

### 当前已收录的 Dify 真实实测卡片
- [lesson_pams-7a9d8bf1.md](lesson_pams-7a9d8bf1.md)：PAMS 首轮属性幻觉拦截与自动回滚实录
- [lesson_pams-47b98bbd.md](lesson_pams-47b98bbd.md)：PAMS `1.00×` 无显著收益微调（CI `[0.978, 1.021]`）拦截实录
- [lesson_mesa-b93dd001.md](lesson_mesa-b93dd001.md)：Mesa `SugarscapeG1mt` 第 1 步 **1-ULP IEEE-754 浮点漂移**（`'0x1.fe3b3ee142310p-2'` vs `'0x1.fe3b3ee142311p-2'`）拦截实录
- [lesson_mesa-577aaa0b.md](lesson_mesa-577aaa0b.md)：Mesa `SugarscapeG1mt` 第 1 步 `sugar_grid_sha256` 属性层写入分歧拦截实录

将本目录新生成的卡片同步上传至 Dify 知识库，即可形成 **Reflexion 反思式记忆闭环**，避免后续轮次重复踩坑。
