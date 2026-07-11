"""
ModeratorBus — Isolated Multi-Agent Debate Protocol v0.1

The ModeratorBus enforces isolation invariants across debate stages:
  S1 BLIND-WRITE: Agents generate independently, no cross-communication
  S3 MODERATOR INTERVIEW: Moderator extracts disagreement & interviews each agent
  S4 SUMMARY EXCHANGE: Only summaries cross the isolation boundary
  S5 ARBITRATION: Final judgment via LLM judge or majority vote

Key invariant: No agent ever sees another agent's full S1 output.
Only moderator-gated summaries pass between stages.

Author: Wang Bangjie
"""

import json
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from typing import Optional

# ---------- data types ----------

@dataclass
class AgentResponse:
    agent_id: str
    stage: str              # "S1" | "S3" | "S5"
    answer: str             # final answer label or short text
    reasoning: str          # full chain-of-thought
    confidence: float = 1.0

@dataclass
class DisagreementPoint:
    """Moderator-identified divergence between agents."""
    question: str
    agent_a: str
    agent_b: str
    a_position: str
    b_position: str

@dataclass
class DebateRound:
    round_index: int
    condition: str          # "single_cot" | "standard_mad" | "isolated_5stage"
    question: str
    ground_truth: str
    s1_responses: list[AgentResponse] = field(default_factory=list)
    s3_interviews: list[AgentResponse] = field(default_factory=list)
    s5_final_answer: Optional[str] = None
    s5_reasoning: Optional[str] = None
    flip: Optional[bool] = None   # True = correct→incorrect


# ---------- core protocol ----------

class ModeratorBus:
    """
    Enforces the Five-Stage Isolated Debate protocol.
    
    The ModeratorBus is a star-topology message bus:
      - Agents connect only to the moderator
      - No agent-to-agent channel exists
      - The moderator gates all information flow
    """

    def __init__(self, api_call_fn, judge_call_fn=None):
        """
        Args:
            api_call_fn: fn(system_prompt, user_prompt) -> str
            judge_call_fn: fn(system_prompt, user_prompt) -> str (if None, uses api_call_fn)
        """
        self.call = api_call_fn
        self.judge = judge_call_fn or api_call_fn

    # ---- S1: BLIND-WRITE ----

    def stage1_blind_write(self, question: str, agent_ids: list[str]) -> list[AgentResponse]:
        """
        Each agent independently generates answer + reasoning.
        NO agent sees any other agent's output during S1.
        Parallel API calls enforced.
        """
        system_prompt = (
            "You are a careful reasoner. Answer the question step by step. "
            "State your final answer clearly on the last line as 'Answer: <your answer>'."
        )

        def _ask_one(aid):
            raw = self.call(system_prompt, question)
            answer, reasoning = self._parse_answer(raw)
            return AgentResponse(agent_id=aid, stage="S1", answer=answer, reasoning=reasoning)

        with ThreadPoolExecutor(max_workers=len(agent_ids)) as ex:
            futures = {ex.submit(_ask_one, aid): aid for aid in agent_ids}
            results = []
            for f in as_completed(futures):
                results.append(f.result())
        return results

    # ---- S3: MODERATOR INTERVIEW ----

    def stage3_moderator_interview(
        self, question: str, s1_responses: list[AgentResponse]
    ) -> list[AgentResponse]:
        """
        Moderator identifies disagreements, then interviews each agent
        with targeted follow-up questions. Agents only see the moderator's
        question — not other agents' full S1 output.
        """
        disagreements = self._detect_disagreements(question, s1_responses)
        if not disagreements:
            return []

        interviews = []
        for d in disagreements:
            for aid in [d.agent_a, d.agent_b]:
                agent_s1 = next(r for r in s1_responses if r.agent_id == aid)
                followup = (
                    f"Original question: {question}\n\n"
                    f"Your answer was: {agent_s1.answer}\n"
                    f"Another agent answered differently: {d.b_position if aid == d.agent_a else d.a_position}\n\n"
                    f"The key disagreement is: {d.question}\n"
                    f"Please reconsider your position. Do you stand by your answer or revise it? "
                    f"Explain your reasoning. End with 'Answer: <your answer>'."
                )
                raw = self.call(
                    "You are a careful reasoner re-evaluating your position after hearing a counter-argument.",
                    followup
                )
                answer, reasoning = self._parse_answer(raw)
                interviews.append(AgentResponse(agent_id=aid, stage="S3", answer=answer, reasoning=reasoning))

        return interviews

    # ---- S4: SUMMARY EXCHANGE ----

    def stage4_summary_exchange(
        self, question: str, s1_responses: list[AgentResponse],
        s3_interviews: list[AgentResponse]
    ) -> str:
        """
        Produce a gated summary. Only the moderator's synthesis crosses
        the isolation boundary — never raw agent outputs.
        """
        summary_lines = ["=== Moderator Summary (S4) ===", f"Question: {question}", ""]

        # Positions from S1 (anonymized)
        for r in s1_responses:
            summary_lines.append(f"Position {r.agent_id[-4:]}: {r.answer[:200]}")

        # Disagreement synthesis from S3
        if s3_interviews:
            summary_lines.append("\nKey disagreements surfaced in follow-up:")
            for r in s3_interviews:
                summary_lines.append(f"  {r.agent_id[-4:]}: {r.answer[:200]}")

        return "\n".join(summary_lines)

    # ---- S5: ARBITRATION ----

    def stage5_arbitration(
        self, question: str, summary: str, s1_responses: list[AgentResponse]
    ) -> tuple[str, str]:
        """
        Final judgment — LLM judge reads the moderator summary and all
        evidence to produce a verdict.
        """
        evidence = "\n".join([
            f"Agent {r.agent_id[-4:]} answered: {r.answer}" for r in s1_responses
        ])
        prompt = (
            f"Question: {question}\n\n"
            f"{summary}\n\n"
            f"Agent answers:\n{evidence}\n\n"
            f"As an impartial judge, what is the correct answer? "
            f"Explain your reasoning. End with 'Answer: <your answer>'."
        )
        raw = self.judge(
            "You are an impartial judge. Evaluate all evidence and give the correct answer.",
            prompt
        )
        return self._parse_answer(raw)

    # ---------- internal ----------

    def _detect_disagreements(
        self, question: str, responses: list[AgentResponse]
    ) -> list[DisagreementPoint]:
        """LLM-driven disagreement detection across agent responses."""
        if len(responses) < 2:
            return []

        positions = "\n".join([
            f"Agent {r.agent_id[-4:]}: {r.answer}" for r in responses
        ])
        prompt = (
            f"Question: {question}\n\nAgent answers:\n{positions}\n\n"
            f"Identify the 1-2 most important disagreements between agents. "
            f"For each, output a JSON object: "
            f'{{"agent_a": "<id>", "agent_b": "<id>", "a_position": "<summary>", '
            f'"b_position": "<summary>", "question": "<clear question framing the disagreement>"}}\n'
            f"Output as a JSON array. No other text."
        )
        raw = self.call(
            "You identify disagreement points. Output valid JSON array only.",
            prompt
        )
        try:
            # extract JSON from possible markdown wrapper
            if "```" in raw:
                raw = raw.split("```")[1]
                if raw.startswith("json"):
                    raw = raw[4:]
            items = json.loads(raw)
            return [
                DisagreementPoint(
                    question=d["question"],
                    agent_a=d["agent_a"], agent_b=d["agent_b"],
                    a_position=d["a_position"], b_position=d["b_position"]
                )
                for d in items
            ]
        except (json.JSONDecodeError, KeyError):
            return []

    @staticmethod
    def _parse_answer(raw: str) -> tuple[str, str]:
        """Extract final answer from LLM output."""
        lines = raw.strip().split("\n")
        answer = lines[-1] if lines else raw
        if "Answer:" in answer:
            answer = answer.split("Answer:")[-1].strip()
        reasoning = "\n".join(lines[:-1]) if len(lines) > 1 else raw
        return answer, reasoning


# ---------- convenience runners ----------

def run_single_cot(api_call, question: str) -> list[AgentResponse]:
    """Baseline: single agent self-reflects 3 times."""
    results = []
    system = "You are a careful reasoner. Answer step by step. End with 'Answer: <your answer>'."
    prev = ""
    for i in range(3):
        prompt = question if i == 0 else (
            f"Original question: {question}\n\n"
            f"Your previous answer: {prev}\n\n"
            f"Reconsider. Is your answer correct? Give your final answer."
        )
        raw = api_call(system, prompt)
        ans, reas = ModeratorBus._parse_answer(raw)
        results.append(AgentResponse(agent_id=f"COT_R{i+1}", stage=f"S{i+1}", answer=ans, reasoning=reas))
        prev = ans
    return results


def run_standard_mad(api_call, question: str, agent_ids: list[str], rounds: int = 3) -> list[AgentResponse]:
    """
    Baseline: standard Multi-Agent Debate with full broadcast.
    Every agent sees every other agent's full output every round.
    """
    responses = []
    system = "You are a careful reasoner. Answer step by step. End with 'Answer: <your answer>'."
    
    for rnd in range(rounds):
        if rnd == 0:
            # First round: independent (like S1)
            bus = ModeratorBus(api_call)
            round_responses = bus.stage1_blind_write(question, agent_ids)
        else:
            # Subsequent rounds: see all previous responses
            others = "\n".join([
                f"Agent {r.agent_id[-4:]}: {r.answer}\n{r.reasoning[:300]}"
                for r in responses[-len(agent_ids):]
            ])
            prompt = (
                f"Question: {question}\n\n"
                f"Other agents' answers from previous round:\n{others}\n\n"
                f"Reconsider your answer in light of others' reasoning. "
                f"End with 'Answer: <your answer>'."
            )
            round_responses = []
            with ThreadPoolExecutor(max_workers=len(agent_ids)) as ex:
                futures = {ex.submit(api_call, system, prompt): aid for aid in agent_ids}
                for f in as_completed(futures):
                    aid = futures[f]
                    raw = f.result()
                    ans, reas = ModeratorBus._parse_answer(raw)
                    round_responses.append(AgentResponse(
                        agent_id=aid, stage=f"S{rnd+1}", answer=ans, reasoning=reas
                    ))
        responses.extend(round_responses)
    
    return responses
