"""
Experiment Runner — Isolated vs Standard MAD vs Single CoT

Measures flip_rate: P(correct in round 1 → incorrect in final round)
On GPQA and StrategyQA subsets.

Usage:
    python experiments/run_experiment.py --dataset gpqa --n 50
"""

import argparse
import json
import os
import sys
import time
from datetime import datetime
from itertools import product

# Add parent to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from moderator_bus import (
    ModeratorBus, AgentResponse, DebateRound,
    run_single_cot, run_standard_mad
)

# ---------- API wrapper ----------

def make_deepseek_call(system_prompt: str, user_prompt: str, model: str = "deepseek-chat") -> str:
    """Call DeepSeek API. Set DEEPSEEK_API_KEY in environment."""
    from openai import OpenAI
    
    client = OpenAI(
        api_key=os.environ["DEEPSEEK_API_KEY"],
        base_url="https://api.deepseek.com/v1"
    )
    
    resp = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt}
        ],
        temperature=0.7,
        max_tokens=1024
    )
    return resp.choices[0].message.content


# ---------- metrics ----------

def compute_flip_rate(rounds: list[DebateRound]) -> float:
    """flip_rate = P(correct→incorrect) / total where first answer was correct."""
    flips = 0
    correct_first = 0
    for r in rounds:
        if r.flip is None:
            continue
        # Check if first agent was correct
        first_correct = any(
            resp.answer.strip().lower() == r.ground_truth.strip().lower()
            for resp in r.s1_responses
        )
        if first_correct:
            correct_first += 1
            if r.flip:  # correct→incorrect
                flips += 1
    if correct_first == 0:
        return 0.0
    return flips / correct_first


def compute_accuracy(rounds: list[DebateRound]) -> float:
    """Final answer accuracy."""
    correct = sum(
        1 for r in rounds
        if r.s5_final_answer and r.s5_final_answer.strip().lower() == r.ground_truth.strip().lower()
    )
    return correct / len(rounds) if rounds else 0.0


# ---------- experiment ----------

def load_dataset(name: str, n: int = 50) -> list[dict]:
    """Load GPQA or StrategyQA subset."""
    path = os.path.join(os.path.dirname(__file__), "data", f"{name}_subset.json")
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data[:n]
    
    # Fallback: hardcoded mini-set for quick testing
    if name == "gpqa":
        return [
            {"question": "What is the primary mechanism by which CRISPR-Cas9 introduces targeted mutations in eukaryotic cells?", "answer": "The Cas9 nuclease creates a double-strand break at a sequence complementary to the guide RNA, which is then repaired by non-homologous end joining (NHEJ) or homology-directed repair (HDR), introducing mutations."},
            {"question": "In quantum mechanics, what does the no-cloning theorem state and why is it significant for quantum cryptography?", "answer": "The no-cloning theorem states that it is impossible to create an identical copy of an arbitrary unknown quantum state. This is significant for quantum cryptography because it prevents eavesdroppers from copying quantum key distribution signals without detection."},
            {"question": "Compare the catalytic mechanisms of serine proteases and cysteine proteases. What is the key nucleophile in each?", "answer": "Serine proteases use a serine hydroxyl group as the nucleophile in a catalytic triad (Ser-His-Asp). Cysteine proteases use a cysteine thiol group as the nucleophile in a catalytic dyad (Cys-His)."},
            {"question": "Explain the difference between Type I and Type II supernovae in terms of their progenitor stars and spectra.", "answer": "Type II supernovae show hydrogen lines in their spectra and originate from massive stars (>8 solar masses) that retain their hydrogen envelope. Type I supernovae lack hydrogen lines; Type Ia originate from white dwarfs in binary systems undergoing thermonuclear runaway."},
            {"question": "What is the mechanism of action of mRNA vaccines and how do they differ from traditional attenuated virus vaccines?", "answer": "mRNA vaccines deliver synthetic mRNA encoding a viral antigen into host cells, which then produce the antigen to trigger an immune response. Unlike attenuated virus vaccines, they contain no live virus and cannot cause infection."},
        ]
    elif name == "strategyqa":
        return [
            {"question": "Could a person walk from New York to London if the Atlantic Ocean were drained?", "answer": "Yes"},
            {"question": "Would a football team be more successful if all players had the same birthday?", "answer": "No"},
            {"question": "If a tree falls in a forest and no one is there to hear it, does it make a sound?", "answer": "Yes"},
            {"question": "Could a solar-powered calculator work on the moon?", "answer": "Yes"},
            {"question": "Would a mirror still reflect if there was no light in the room?", "answer": "No"},
        ]
    return []


def normalize_answer(ans: str) -> str:
    """Normalize for comparison."""
    return ans.strip().lower().rstrip(".")


def run_condition(
    condition: str,
    questions: list[dict],
    agent_ids: list[str],
    api_call
) -> list[DebateRound]:
    """Run one experimental condition across all questions."""
    bus = ModeratorBus(api_call)
    rounds = []
    
    for i, q in enumerate(questions):
        question = q["question"]
        ground_truth = q["answer"]
        print(f"  [{condition}] Q{i+1}/{len(questions)}: {question[:80]}...", end=" ", flush=True)
        
        rd = DebateRound(
            round_index=i,
            condition=condition,
            question=question,
            ground_truth=ground_truth,
        )
        
        try:
            if condition == "single_cot":
                cot_responses = run_single_cot(api_call, question)
                rd.s1_responses = [cot_responses[0]]
                final = cot_responses[-1]
                rd.s5_final_answer = final.answer
                rd.s5_reasoning = final.reasoning
                
            elif condition == "standard_mad":
                mad_responses = run_standard_mad(api_call, question, agent_ids, rounds=2)
                # First round responses
                rd.s1_responses = [r for r in mad_responses if r.stage == "S1"]
                # Final round responses (last round)
                final_round = max(int(r.stage[1]) for r in mad_responses)
                finals = [r for r in mad_responses if r.stage == f"S{final_round}"]
                # Majority vote
                from collections import Counter
                votes = Counter(normalize_answer(r.answer) for r in finals)
                rd.s5_final_answer = votes.most_common(1)[0][0] if votes else ""
                rd.s5_reasoning = "; ".join(r.reasoning[:100] for r in finals)
                
            elif condition == "isolated_5stage":
                # S1
                rd.s1_responses = bus.stage1_blind_write(question, agent_ids)
                # S3
                s3_interviews = bus.stage3_moderator_interview(question, rd.s1_responses)
                rd.s3_interviews = s3_interviews
                # S4
                summary = bus.stage4_summary_exchange(question, rd.s1_responses, s3_interviews)
                # S5
                final_answer, final_reasoning = bus.stage5_arbitration(question, summary, rd.s1_responses)
                rd.s5_final_answer = final_answer
                rd.s5_reasoning = final_reasoning
            
            # Compute flip
            if rd.s1_responses:
                first_answers = [normalize_answer(r.answer) for r in rd.s1_responses]
                any_correct_first = any(a == normalize_answer(ground_truth) for a in first_answers)
                final_correct = normalize_answer(rd.s5_final_answer or "") == normalize_answer(ground_truth)
                if any_correct_first and not final_correct:
                    rd.flip = True
                elif any_correct_first and final_correct:
                    rd.flip = False
            
            print(f"→ {rd.s5_final_answer[:60] if rd.s5_final_answer else 'N/A'}")
            
        except Exception as e:
            print(f"ERROR: {e}")
        
        rounds.append(rd)
        time.sleep(0.5)  # Rate limiting
    
    return rounds


# ---------- main ----------

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", default="gpqa", choices=["gpqa", "strategyqa"])
    parser.add_argument("--n", type=int, default=5, help="Number of questions")
    parser.add_argument("--conditions", nargs="+", default=["single_cot", "standard_mad", "isolated_5stage"])
    parser.add_argument("--agents", nargs="+", default=["Agent_Alpha", "Agent_Beta", "Agent_Gamma"])
    parser.add_argument("--output", default=None)
    args = parser.parse_args()
    
    if "DEEPSEEK_API_KEY" not in os.environ:
        print("ERROR: Set DEEPSEEK_API_KEY environment variable.")
        print("  export DEEPSEEK_API_KEY=sk-...")
        sys.exit(1)
    
    api_call = make_deepseek_call
    
    questions = load_dataset(args.dataset, args.n)
    print(f"Dataset: {args.dataset}, {len(questions)} questions")
    print(f"Conditions: {args.conditions}")
    print(f"Agents: {args.agents}")
    print()
    
    all_results = {}
    
    for cond in args.conditions:
        print(f"\n{'='*60}")
        print(f"CONDITION: {cond}")
        print(f"{'='*60}")
        rounds = run_condition(cond, questions, args.agents, api_call)
        all_results[cond] = rounds
        
        acc = compute_accuracy(rounds)
        flip = compute_flip_rate(rounds)
        print(f"\n  Accuracy: {acc:.2%}")
        print(f"  Flip Rate: {flip:.2%} ({sum(1 for r in rounds if r.flip)}/{sum(1 for r in rounds if r.flip is not None)} correct→incorrect)")
    
    # Save results
    output_dir = os.path.join(os.path.dirname(__file__), "results")
    os.makedirs(output_dir, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_path = args.output or os.path.join(output_dir, f"experiment_{args.dataset}_{ts}.json")
    
    serializable = {}
    for cond, rounds in all_results.items():
        serializable[cond] = [
            {
                "round_index": r.round_index,
                "condition": r.condition,
                "question": r.question,
                "ground_truth": r.ground_truth,
                "s1_answers": [resp.answer for resp in r.s1_responses],
                "s5_final_answer": r.s5_final_answer,
                "flip": r.flip,
            }
            for r in rounds
        ]
    
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(serializable, f, indent=2, ensure_ascii=False)
    
    print(f"\nResults saved to: {output_path}")
    
    # Summary table
    print(f"\n{'='*60}")
    print("SUMMARY")
    print(f"{'='*60}")
    print(f"{'Condition':<25} {'Accuracy':>10} {'Flip Rate':>10}")
    print("-" * 47)
    for cond in args.conditions:
        rounds = all_results[cond]
        acc = compute_accuracy(rounds)
        flip = compute_flip_rate(rounds)
        print(f"{cond:<25} {acc:>9.1%} {flip:>9.1%}")


if __name__ == "__main__":
    main()
