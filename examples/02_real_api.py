"""Example 2: Real API — Isolated Debate with OpenAI
====================================================

Requires: pip install openai
Set: export OPENAI_API_KEY=sk-...
"""

import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from moderator_bus import ModeratorBus


def call_openai(system: str, prompt: str, model: str = "gpt-4o-mini") -> str:
    from openai import OpenAI
    client = OpenAI()
    resp = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": prompt},
        ],
        temperature=0.7,
    )
    return resp.choices[0].message.content


def main():
    agent_call = lambda s, p: call_openai(s, p, "gpt-4o-mini")
    judge_call = lambda s, p: call_openai(s, p, "gpt-4o")
    moderator = ModeratorBus(api_call_fn=agent_call, judge_call_fn=judge_call)

    question = (
        "A publicly traded AI company announced $5B investment in nuclear power "
        "for data centers. Stock dropped 8%. Buy or sell?"
    )
    agents = ["ValueInvestor", "GrowthInvestor", "RiskAnalyst"]

    print("Running Five-Stage Isolated Debate...\n")
    s1 = moderator.stage1_blind_write(question, agents)
    for r in s1:
        print(f"  [{r.agent_id}]: {r.answer}")

    s3 = moderator.stage3_moderator_interview(question, s1)
    s4 = moderator.stage4_summary_exchange(question, s1, s3)
    verdict = moderator.stage5_arbitration(question, s4)
    print(f"\nFINAL VERDICT:\n{verdict}")


if __name__ == "__main__":
    main()
