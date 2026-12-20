# Technology registry

On-demand reference. Load only when choosing a tool for 3KPR. Facts were checked on 2026-12-20 against the listed primary sources (package registries, official docs, GitHub releases). Re-check versions before relying on them. **Inferred** marks a conclusion not stated by a source.

Status: **Approved** (in use) · **Experimental** (next trial) · **Pending verification** · **Rejected** (for 3KPR, with reason) · **Superseded**.

## Researched

| Tool | Status | Version (date) | License | Install / runtime | Use for 3KPR | Limits and cost | Source |
|---|---|---|---|---|---|---|---|
| Python stdlib grader (`tests/grade.py`) | Approved | in repo | MIT (repo) | Python 3.12 | Structural grading of runs; no dependency | No judgement of reason quality | `docs/V2_REVIEW.md` §5 |
| Promptfoo | Rejected (2026-12-20) | 0.128.0 (2026-12-13) | MIT | `npx promptfoo@latest`; Node `^22.22.2 \|\| ^24.15.0 \|\| >=26` (local 24.18.0 fits); plus `@anthropic-ai/claude-agent-sdk` | Repeatable eval harness: provider `anthropic:claude-agent-sdk` runs the real skill (`setting_sources: [project]`, `copy_working_dir` per test, `max_budget_usd`), `--repeat N` for consistency, `python` assertions can call `grade.py` | Default grader is OpenAI: set `--grader` explicitly; each run spends model usage; telemetry on by default (`PROMPTFOO_DISABLE_TELEMETRY=1`). Anthropic's Agent SDK docs direct users to API-key auth, and an API key would add charges; `tests/run_eval.py` with `claude -p` does the same job with no dependency | registry.npmjs.org/promptfoo; promptfoo.dev/docs/providers/claude-agent-sdk/; code.claude.com/docs/en/agent-sdk/overview |
| `claude -p` headless runner (`tests/run_eval.py`) | Approved | Claude Code 2.1.347 | n/a | installed CLI | Repeatable graded runs on the user's own subscription login (documented for `-p`); usage and cache tokens per run | ~1-1.5 M input tokens per fixture run, ~95% cache reads | code.claude.com/docs/en/headless |
| Claude Code OpenTelemetry export | Experimental | built in | n/a | env `CLAUDE_CODE_ENABLE_TELEMETRY=1` + an exporter (e.g. console) | Per-run tokens, cost, duration, tool calls (`claude_code.token.usage`, `claude_code.cost.usage`, `claude_code.api_request`) at no extra cost | GenAI conventions are "Development" status; not settable from a repo's `.claude/settings.json` | code.claude.com/docs/en/monitoring-usage; github.com/open-telemetry/semantic-conventions-genai |
| GEPA | Rejected for now | 0.1.4 (2026-07-15) | MIT | `pip install gepa`; Python 3.10–3.14 | `optimize_anything` evolves any text against an evaluator; `gskill` learns Claude Code skills | Needs a reliable evaluator, a training set (docs suggest ~100+ records) and many paid model calls; examples use OpenAI, Anthropic via LiteLLM is **inferred**. Revisit with an API budget and a failing metric | pypi.org/pypi/gepa; gepa.dev/guides/gskill |
| DSPy | Rejected | 3.5.1 (2026-12-18) | MIT | `pip install dspy`; Python 3.10–3.15 | Optimizes DSPy programs, not Markdown skills | The skill would have to be rewritten as a Python program; paid calls; GEPA alone covers the useful part | pypi.org/pypi/dspy; dspy.ai |
| MLflow | Rejected | 3.18.2 (2026-12-17) | Apache-2.0 | `pip install mlflow` | GenAI eval, judges, prompt registry, GEPA optimizer | Tracking server and UI for ~5 runs per change; prompt registry does not map to a SKILL.md in git; judges need API keys | pypi.org/pypi/mlflow; mlflow.org/docs/latest/genai/ |
| Hypothesis | Rejected for now | 6.177.1 (2026-12-17) | MPL-2.0 | `pip install hypothesis`; Python ≥3.11 | Property tests for deterministic helper code only | Cannot grade model output; the only code here is a 100-line grader. Metamorphic fixtures test the skill without it | pypi.org/pypi/hypothesis |
| Z3 | Rejected | 5.5.0 (2026-12-05) | MIT | `pip install z3-solver` | None today; could check consistency of a formalized rule set | No precise correctness property here to prove | pypi.org/pypi/z3-solver |
| Alloy | Rejected | 6.2.0 (2025-01-09) | MIT/Apache text ambiguous | Java 17+ jar | None | JVM, learning curve, no matching property | github.com/AlloyTools/org.alloytools.alloy |

## Not researched: out of scope for 3KPR

Rejected for the default workflow without a fact sheet, because 3KPR reviews Markdown and has no source code, binaries, numeric models or physical systems. Re-open only when a reviewed project needs one.

| Tool | Reason |
|---|---|
| Tree-sitter, ast-grep | **Pending verification**, not rejected: possible use is checking claims about code symbols in a reviewed project's docs. Adopt if a run shows grep failing at that. |
| Optuna | Hyperparameter search; nothing numeric to tune. |
| LLVM, Ghidra, LIEF | Compilers and binaries; no binaries here. |
| TLA+, Lean 4, Isabelle/HOL, cvc5 | Formal proofs; no specified property (see Z3). |
| Qiskit, Cirq, PennyLane | Quantum; no quantum workload. |
| NVIDIA Warp, Taichi | GPU simulation; no simulation workload. |
| OR-Tools | Optimization models; no scheduling or routing problem. |
| NetworkX | Graphs; a link check needs no graph library. |
| SymPy | Symbolic math; none here. |
| PyMC, DoWhy | Bayesian and causal inference; sample sizes are 3–5 runs. |
| OpenTelemetry SDK (own instrumentation) | Claude Code's built-in export (above) already covers it. |
