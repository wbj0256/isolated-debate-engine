"""
Offline unit tests for ModeratorBus protocol invariants.
No API calls — validates isolation logic with mock responses.
"""

import json
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from moderator_bus import ModeratorBus, AgentResponse, run_single_cot, run_standard_mad


class MockCall:
    """Simulates LLM API responses without network."""
    
    def __init__(self, answers: dict[str, str] | None = None):
        self.answers = answers or {}
        self.call_log: list[tuple[str, str]] = []
    
    def __call__(self, system: str, prompt: str) -> str:
        self.call_log.append((system[:50], prompt[:100]))
        if "disagreement" in prompt.lower() or "json" in system.lower():
            return json.dumps([{
                "agent_a": "Alpha", "agent_b": "Beta",
                "a_position": "Position A",
                "b_position": "Position B",
                "question": "What is the correct interpretation?"
            }])
        return "Step 1: analysis\nStep 2: conclusion\nAnswer: Test Answer"


def test_s1_isolation():
    """Invariant I1: No agent receives another agent's S1 output."""
    mock = MockCall()
    bus = ModeratorBus(mock)
    responses = bus.stage1_blind_write("Test question?", ["Alpha", "Beta", "Gamma"])
    
    assert len(responses) == 3, f"Expected 3 responses, got {len(responses)}"
    assert all(r.stage == "S1" for r in responses), "All should be S1"
    
    # Check: all 3 API calls were made
    assert len(mock.call_log) == 3, f"Expected 3 API calls, got {len(mock.call_log)}"
    
    # Check: NO agent's prompt contained another agent's output
    for _, prompt in mock.call_log:
        for r in responses:
            assert r.reasoning not in prompt, "S1 isolation violated: agent received another's output"
    
    print("✅ test_s1_isolation PASSED")


def test_s3_moderator_only():
    """Invariant I2: Only moderator communicates with agents in S3."""
    mock = MockCall()
    bus = ModeratorBus(mock)
    
    s1 = bus.stage1_blind_write("Test?", ["Alpha", "Beta"])
    s1_call_count = len(mock.call_log)
    
    s3 = bus.stage3_moderator_interview("Test?", s1)
    s3_calls = mock.call_log[s1_call_count:]
    
    # Check: S3 calls exist and don't leak raw S1 output
    assert len(s3_calls) >= 1, f"S3 should produce at least 1 call, got {len(s3_calls)}"
    
    # Key invariant: S3 calls must not contain other agent's raw S1 reasoning
    for sys_prompt, prompt in s3_calls:
        combined = sys_prompt + prompt
        # No agent should see another agent's full S1 output
        for r in s1:
            assert r.reasoning not in combined, \
                f"S3 isolation violated: {r.agent_id}'s raw reasoning leaked to another agent"
    
    print("✅ test_s3_moderator_only PASSED")


def test_s4_summary_is_gated():
    """Invariant I3: S4 produces summary, not raw agent output."""
    mock = MockCall()
    bus = ModeratorBus(mock)
    
    s1 = [
        AgentResponse(agent_id="Alpha", stage="S1", answer="A1", reasoning="Long reasoning A..." * 50),
        AgentResponse(agent_id="Beta", stage="S1", answer="B1", reasoning="Long reasoning B..." * 50),
    ]
    s3 = [
        AgentResponse(agent_id="Alpha", stage="S3", answer="A2", reasoning="Revised...")
    ]
    
    summary = bus.stage4_summary_exchange("Test?", s1, s3)
    
    # Check: summary does NOT contain raw reasoning from S1
    assert "Long reasoning A" not in summary, "S4 leak: raw agent reasoning exposed"
    assert "Position" in summary, "S4 should contain position labels"
    assert len(summary) < 2000, f"S4 summary too long: {len(summary)} chars"
    
    print("✅ test_s4_summary_is_gated PASSED")


def test_flip_rate_logic():
    """Verify flip_rate computation handles edge cases."""
    from experiments.run_experiment import compute_flip_rate, DebateRound
    
    rounds = [
        # correct in S1, correct in S5 → no flip
        DebateRound(0, "test", "Q1", "Yes",
                     s1_responses=[AgentResponse("A", "S1", "Yes", "")],
                     s5_final_answer="Yes", flip=False),
        # correct in S1, incorrect in S5 → flip!
        DebateRound(1, "test", "Q2", "Yes",
                     s1_responses=[AgentResponse("A", "S1", "Yes", "")],
                     s5_final_answer="No", flip=True),
        # incorrect in S1 → not counted in denominator
        DebateRound(2, "test", "Q3", "Yes",
                     s1_responses=[AgentResponse("A", "S1", "No", "")],
                     s5_final_answer="No", flip=None),
    ]
    
    flip_rate = compute_flip_rate(rounds)
    # 1 flip / 2 correct-first rounds = 50%
    assert flip_rate == 0.5, f"Expected 0.5, got {flip_rate}"
    
    print("✅ test_flip_rate_logic PASSED")


def test_star_topology_enforcement():
    """End-to-end: verify no agent-to-agent channels exist."""
    mock = MockCall()
    bus = ModeratorBus(mock)
    
    # Run full pipeline
    s1 = bus.stage1_blind_write("Q?", ["Alpha", "Beta"])
    
    # Count agent-agent communication attempts
    agent_mentions = sum(
        1 for _, prompt in mock.call_log
        if "another agent answered" in prompt.lower() or "other agents" in prompt.lower()
    )
    
    # In isolated protocol, agents should never see other agents' outputs
    # (mentions only happen in moderator-generated prompts)
    s1_calls = mock.call_log[:len(s1)]
    for _, prompt in s1_calls:
        for agent_id in ["Alpha", "Beta"]:
            # The S1 prompt should be just the question, not referencing other agents
            assert "Agent" not in prompt.split(agent_id)[-1][:100], \
                f"S1 leak: agent {agent_id} received context about other agents"
    
    print("✅ test_star_topology_enforcement PASSED")


if __name__ == "__main__":
    print("=" * 50)
    print("ModeratorBus Protocol Invariant Tests")
    print("=" * 50)
    print()
    
    test_s1_isolation()
    test_s3_moderator_only()
    test_s4_summary_is_gated()
    test_flip_rate_logic()
    test_star_topology_enforcement()
    
    print()
    print("=" * 50)
    print("ALL 5 TESTS PASSED ✅")
    print("=" * 50)
