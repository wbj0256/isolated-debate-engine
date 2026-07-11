# Star Deliberation Protocol Specification

> **Canonical specification:** [`spec/protocol_spec.md`](spec/protocol_spec.md)

## Quick Reference

- **Protocol name:** Five-Stage Isolated Debate (Star Deliberation)
- **Topology:** Star — moderator-gated, no agent-to-agent channels
- **Isolation invariants:**
  1. No agent receives another's S1 output
  2. Only moderator-gated summaries cross stages
  3. All stages are append-only; no retroactive modification
- **Comparison:** Isolated-5Stage prevents error propagation in Standard MAD
- **Related work:** MCP (Anthropic), A2A (Google), ACP (community)

See the [full specification](spec/protocol_spec.md).
