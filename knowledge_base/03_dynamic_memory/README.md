# Dynamic Negative-Result Memory (Layer 3 RAG)

This directory stores automatically generated **Anti-Pattern & Failure Lesson Cards** emitted by `perfagent/ledger.py` whenever a candidate optimization is rejected by:

- **Determinism / Butterfly-Effect Gate (`REJECT_DETERMINISM`)**: exact `first_divergence_step` and diverged channel (`order_book`, `accounts`, `rng_state`, `agents_state`, etc.).
- **Paired Benchmark Regression Gate (`REJECT_REGRESSION` / `REJECT_NO_GAIN`)**: measured speedup and 95% confidence interval showing negative or insignificant gain.
- **Anti-Cheat Guard (`REJECT_ANTI_CHEAT`)**: blocked attempts to edit protected reference or verifier files.

Uploading new cards from this folder into Dify's Knowledge Base closes the **Reflexion / Episodic Memory RAG** loop so future rounds never repeat failed hypotheses.
