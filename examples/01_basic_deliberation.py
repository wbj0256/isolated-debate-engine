"""Example 1: Basic Deliberation — Zero Dependencies, Runs Instantly
================================================================

Uses a mock LLM to demonstrate the complete Five-Stage Isolated Debate
protocol with zero API calls. Runs in < 1 second.
"""

import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from moderator_bus import ModeratorBus


class MockLLM:
    def __init__(self):
        self.call_count = 0

    def __call__(self, system: str, prompt: str) -> str:
        self.call_count += 1
        if "Analyst" in system or "analyst" in prompt.lower():
            return "Analysis suggests the asset is undervalued.\nAnswer: BUY"
        if "Risk" in system or "risk" in prompt.lower():
            return "Risk metrics exceed thresholds.\nAnswer: SELL"
        if "Skeptic" in system or "skeptic" in prompt.lower():
            return "The assumptions are too optimistic.\nAnswer: HOLD"
        return "Evidence is mixed.\nAnswer: HOLD"


def main():
    mock = MockLLM()
    moderator = ModeratorBus(api_call_fn=mock)
    question = "Should we invest $10M in XYZ Corp?"
    agents = ["Analyst", "RiskManager", "Skeptic"]

    s1 = moderator.stage1_blind_write(question, agents)
    print("S1 BLIND-WRITE:")
    for r in s1:
        print(f"  [{r.agent_id}] -> {r.answer}")

    s3 = moderator.stage3_moderator_interview(question, s1)
    if s3:
        print(f"\nS3: {len(s3)} follow-up interviews")

    s4 = moderator.stage4_summary_exchange(question, s1, s3)
    verdict = moderator.stage5_arbitration(question, s4)
    print(f"\nFINAL VERDICT: {verdict[:200]}...")
    print(f"Total LLM calls: {mock.call_count}")


if __name__ == "__main__":
    main()
