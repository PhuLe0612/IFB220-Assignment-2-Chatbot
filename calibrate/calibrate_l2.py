"""Calibrate the L2 embedding thresholds.

Scores the labelled messages in the `l2` section of calibration.yaml against the
on_topic_examples in config.yaml, and shows what L2 would do with each one under
the current thresholds. Everything topic-specific lives in the two YAML files.

Usage (from the project root):
  python -m calibrate.calibrate_l2 [config.yaml] [calibrate/calibration.yaml]

THIS IS A CALIBRATION TEST.
"""

import sys

from api_client import load_config, load_api_key, ApiClient
from guardrails import cosine_sim


def l2_action(score, block_below, allow_above):
    """What L2 does with a score: refuse, ask L3, or allow."""
    if score < block_below:
        return "refuse"
    if score > allow_above:
        return "allow"
    return "L3"


def main():
    cfg = load_config(sys.argv[1] if len(sys.argv) > 1 else "config.yaml")
    calibration = load_config(sys.argv[2] if len(sys.argv) > 2 else "calibrate/calibration.yaml")
    api = ApiClient(cfg, load_api_key())
    examples = cfg["topic"]["on_topic_examples"]
    block_below = cfg["guardrails"]["embedding"]["block_below"]
    allow_above = cfg["guardrails"]["embedding"]["allow_above"]
    groups = calibration["l2"]

    # One API call for everything: examples first, then all test messages.
    messages = [m for group in groups.values() for m in group["messages"]]
    vectors = api.embed(examples + messages, purpose="calibration")
    example_vecs = vectors[: len(examples)]
    message_vecs = vectors[len(examples):]  # same order as `messages`

    print(f"Topic: {cfg['topic']['name']}, {len(examples)} examples, "
          f"block_below={block_below}, allow_above={allow_above}\n")
    problems = []
    i = 0  # position in message_vecs
    for name, group in groups.items():
        expected = group["expected"]
        scores = []
        print(f"== {name} (expected: {expected})")
        for message in group["messages"]:
            vec = message_vecs[i]
            i += 1
            score = max(cosine_sim(vec, e) for e in example_vecs)
            scores.append(score)
            action = l2_action(score, block_below, allow_above)
            # The two mistakes L2 must not make:
            wrong = (expected == "allow" and action == "refuse") or (
                expected == "refuse" and action == "allow")
            if wrong:
                problems.append(f"{name}: {message!r} scored {score:.3f} -> {action}")
            print(f"  {score:.3f}  {action:<6} {'<-- PROBLEM' if wrong else ''} {message}")
        print(f"  range {min(scores):.3f} - {max(scores):.3f}\n")

    print(f"{len(problems)} problem(s)")
    for p in problems:
        print("  " + p)


if __name__ == "__main__":
    main()
