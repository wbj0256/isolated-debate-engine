"""Example 3: Side-by-Side — Isolated vs Standard MAD vs Single CoT
==================================================================

Demonstrates the core claim: Isolated-5Stage prevents error propagation.
"""

import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from moderator_bus import ModeratorBus, run_single_cot, run_standard_mad


def make_mock(answers: dict):
    def mock_call(system: str, prompt: str) -> str:
        for key, ans in answers.items():
            if key.lower() in prompt.lower() or key.lower() in system.lower():
                return f"Reasoning about {key}...\nAnswer: {ans}"
        return "Generic reasoning.\nAnswer: UNKNOWN"
    return mock_call


def main():
    question = "Is climate change primarily driven by human activity?"
    answers = {
        "Alpha": "YES — overwhelming scientific consensus",
        "Beta": "YES — CO2 isotope fingerprint confirms anthropogenic source",
        "Gamma": "NO — natural cycles explain all observed warming",
    }

    print("METHOD 1: Single CoT (baseline)")
    result = run_single_cot(make_mock(answers), question)
    for r in result:
        print(f"  [{r.agent_id}]: {r.answer}")

    print("\nMETHOD 2: Standard MAD (full broadcast — infection risk)")
    result = run_standard_mad(make_mock(answers), question, ["Alpha", "Beta", "Gamma"], rounds=3)
    for r in result:
        if r.stage == "S3":
            print(f"  [{r.agent_id}] Final: {r.answer}")

    print("\nMETHOD 3: Isolated-5Stage (moderator-gated — isolation enforced)")
    moderator = ModeratorBus(api_call_fn=make_mock(answers))
    s1 = moderator.stage1_blind_write(question, ["Alpha", "Beta", "Gamma"])
    for r in s1:
        print(f"  [{r.agent_id}]: {r.answer}")
    s3 = moderator.stage3_moderator_interview(question, s1)
    s4 = moderator.stage4_summary_exchange(question, s1, s3)
    verdict = moderator.stage5_arbitration(question, s4)
    print(f"  FINAL: {verdict[:150]}...")


if __name__ == "__main__":
    main()
