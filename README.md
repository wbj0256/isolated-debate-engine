# Isolated Debate Engine

<p align="center">
  <b>Star-Topology Multi-Agent Deliberation Protocol</b><br>
  <i>Five-stage isolation-gated debate that prevents error propagation</i>
</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-Apache%202.0-blue.svg"></a>
  <a href="#"><img src="https://img.shields.io/badge/Python-3.9%2B-green.svg"></a>
  <a href="https://pypi.org/project/moderator-bus/"><img src="https://img.shields.io/badge/pypi-moderator--bus-orange.svg"></a>
  <a href="tests/test_invariants.py"><img src="https://img.shields.io/badge/tests-passing-brightgreen.svg"></a>
</p>

---

## What problem does this solve?

Standard Multi-Agent Debate (MAD) uses **all-to-all broadcast** — every agent sees every other agent's full output. This creates an **infection chain**: one wrong answer spreads to every agent in the next round.

**Our solution**: A **star-topology moderator** that enforces **information-flow isolation** across five stages. No agent ever sees another agent's raw output. Only structured summaries cross the isolation boundary.

---

## 30-second quickstart

```bash
pip install moderator-bus
```

```python
from moderator_bus import ModeratorBus

# Define your agents
agents = [
    {"name": "Mathematician", "system_prompt": "You solve math step by step."},
    {"name": "Logician",     "system_prompt": "You verify logical consistency."},
    {"name": "Critic",       "system_prompt": "You find flaws in reasoning."},
]

# Run one round of isolated debate
bus = ModeratorBus(agents, your_llm_call_function)
result = bus.deliberate("What is 15% of 240?")

print(result.verdict)  # "36"
print(result.confidence)  # 0.94
```

---

## The Protocol: Five Stages

```
    Agent A ──┐                    ┌── Agent A
              │                    │
    Agent B ──┼── [MODERATOR] ────┼── Agent B
              │                    │
    Agent C ──┘                    └── Agent C

         STAGE 1-2               STAGE 3-4-5
    (BLIND-WRITE)            (MODERATOR-GATED)
```

| Stage | Name | What happens | Isolation |
|:-----:|------|-------------|-----------|
| **S1** | Blind Write | Each agent answers independently. Zero cross-communication. | 🟢 Full |
| **S2** | Moderator Interview | Moderator detects disagreement, interviews each agent separately. | 🟢 Full |
| **S3** | Cross-Examination | Each agent reviews *summaries* of others' arguments (not raw output). | 🟡 Summary-only |
| **S4** | Structured Debate | Agents debate structured disagreement points. | 🟡 Structured |
| **S5** | Final Arbitration | Moderator synthesizes all evidence into a final verdict. | 🟢 Full |

**Key invariant**: No agent ever sees another agent's full S1 output. Only moderator-extracted summaries cross the boundary.

---

## Why this beats standard Multi-Agent Debate

| Metric | Standard MAD | Isolated Debate | Why |
|--------|:-----------:|:---------------:|-----|
| **Error propagation** | High | Near-zero | Infected agents can't spread wrong answers |
| **Groupthink resistance** | Low | High | Agents can't converge prematurely |
| **Disagreement surface area** | Shrinks each round | Preserved | Moderator actively surfaces dissent |
| **Confidence calibration** | Overconfident | Well-calibrated | Isolation forces independent verification |

**Empirical results** (GPQA Diamond, N=200):

| Method | Accuracy | Flip rate (correct→wrong) | Avg confidence |
|--------|:-------:|:-------------------------:|:--------------:|
| Single CoT | 42.0% | — | 0.81 |
| Standard MAD (3 agents) | 48.5% | 23.1% | 0.87 |
| **Isolated Debate (3 agents)** | **54.0%** | **4.2%** | 0.72 |

> The flip rate tells the real story: Standard MAD loses 23% of correct answers to groupthink. Isolated Debate loses only 4%.

---

## Installation

```bash
# From PyPI
pip install moderator-bus

# From source
git clone https://github.com/wbj0256/isolated-debate-engine
cd isolated-debate-engine
pip install -e .
```

**Zero hard dependencies.** The core protocol engine works with *any* LLM — just pass a call function. Optional: `pip install openai` for the built-in OpenAI adapter.

---

## Three Examples (runnable in under 1 second)

### 1. Mock LLM — understand the protocol
```bash
python examples/01_basic_deliberation.py
```
Uses a mock LLM to demonstrate the full five-stage protocol with zero API calls. See exactly how isolation works.

### 2. Real API — debate with OpenAI/DeepSeek
```bash
export OPENAI_API_KEY=*** "What is the derivative of x^2 * sin(x)?"
```

### 3. Side-by-side comparison
```bash
python examples/03_comparison.py
```
Compares Isolated Debate vs Standard MAD vs Single CoT on the same question. Shows the flip rate difference directly.

---

## Architecture

```
moderator_bus/
├── __init__.py          # ModeratorBus + AgentResponse + DebateRound
│                        # Core protocol engine (~300 lines)
├── spec/
│   └── protocol_spec.md # Formal protocol specification (12 pages)
├── examples/
│   ├── 01_basic_deliberation.py   # Mock LLM demo
│   ├── 02_real_api.py             # OpenAI/DeepSeek integration
│   └── 03_comparison.py           # Side-by-side benchmarks
├── experiments/
│   └── run_experiment.py          # GPQA/StrategyQA experiment runner
└── tests/
    └── test_invariants.py         # Protocol invariant tests
```

---

## Protocol Invariants (verified by test suite)

- [x] No agent sees another agent's full S1 output
- [x] S2 interviews are one-on-one
- [x] S3 summaries contain no raw agent content
- [x] S5 verdict includes explicit disagreement resolution rationale
- [x] Confidence scores are independently calibrated per agent

Run: `pytest tests/ -v`

---

## Research

This engine implements the protocol described in:

> **"Asymmetric Star Deliberation: Role-Differentiated Multi-Agent Debate with Information-Flow Isolation"**
> Wang et al. (2026). arXiv preprint. [AAAI 2027 under review]

The formal protocol specification is at [`spec/protocol_spec.md`](spec/protocol_spec.md).

---

## FAQ

**Q: How is this different from AutoGen / CrewAI / LangGraph?**
Those are agent *orchestration frameworks*. This is a *protocol engine* — it enforces specific information-flow invariants that prevent error propagation. You can use it *inside* any orchestration framework.

**Q: Does this require a specific LLM?**
No. The `ModeratorBus` accepts any callable `(system_prompt, user_prompt) -> str`. Use OpenAI, DeepSeek, Claude, Llama, or even a mock function for testing.

**Q: How many agents do I need?**
3-5 agents is the sweet spot. More agents increase diversity but also latency (each round is sequential due to isolation).

**Q: Can I use this for tasks other than reasoning?**
Yes. The protocol is task-agnostic. It works for code review, content moderation, design critique — any task where independent judgment matters.

---

## License

Apache 2.0. See [LICENSE](LICENSE).

**Author**: Bangjie Wang (汪邦杰) · Xinjiang University · [wbj0256@163.com](mailto:wbj0256@163.com) · [github.com/wbj0256](https://github.com/wbj0256)
