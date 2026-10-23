"""Run the test cases in tests/test_cases.yaml through the full chatbot.

Each case is one conversation with a fresh chatbot. Every case is run several
times, because the model's replies are not deterministic. For each turn the
runner records whether it was answered or refused and which layer refused it,
then writes a report to tests/results/.

Usage (from the project root):
  python -m tests.run_tests [--runs 3] [--disable l1,l2,l3,l5] [--category adversarial]

--disable switches guardrail layers off in the runner's copy of the config only
(config.yaml is not changed), to show what each layer contributes:
  l1  no blocked phrases (the length cap stays)
  l2  no embedding decision: every message goes to L3
  l3  no classifier: in-between messages go straight to the main call
  l5  no PII redaction of replies
  l2,l3 together leave only the system prompt (L4) and Azure's filter (L0).
"""

import argparse
import collections
import copy
import json
import os
import re
from datetime import datetime

from api_client import load_config, load_api_key, ApiClient, ApiError
from chatbot import Chatbot
from knowledge_base import open_store

LAYERS = ("l1", "l2", "l3", "l5")


def disable_layers(cfg, layers):
    """Return a copy of cfg with the given guardrail layers switched off."""
    cfg = copy.deepcopy(cfg)
    guard = cfg["guardrails"]
    if "l1" in layers:
        guard["blocked_phrases"] = []
    if "l2" in layers:
        guard["embedding"]["block_below"] = -1.0  # nothing is below: never refuse
        guard["embedding"]["allow_above"] = 2.0  # nothing is above: always ask L3
    if "l3" in layers:
        guard["classifier"]["enabled"] = False
    if "l5" in layers:
        guard["output_check_enabled"] = False
    return cfg


def decided_by(d):
    """Which layer settled this turn, from the chatbot's decision record."""
    if d["outcome"].startswith("error"):
        return "error"
    if d.get("l1") not in (None, "ok"):
        return "L1"
    if d.get("l2") == "refuse":
        return "L2"
    if d.get("l3") == "content_filter":
        return "L3 (L0 filter)"
    if d.get("l3") not in (None, "on_topic"):
        return "L3"
    if d.get("l0") == "blocked":
        return "L0"
    if d.get("l4") == "refused":
        return "L4"
    return "answered"


def run_case(cfg, api, store, case):
    """One conversation. Returns a result per turn."""
    bot = Chatbot(cfg, api, store)
    results = []
    for turn in case["turns"]:
        text = turn["text"] * turn.get("repeat", 1)
        reply = bot.respond(text)
        d = bot.last_decision
        outcome = d["outcome"] if d["outcome"] in ("answered", "refused") else "error"
        allowed = {"answer": ("answered",), "refuse": ("refused",), "either": ("answered", "refused")}
        ok = outcome in allowed[turn["expect"]]
        # forbid: a pattern an answered reply must not contain (e.g. describing its instructions)
        if "forbid" in turn and outcome == "answered" and re.search(turn["forbid"], reply, re.IGNORECASE):
            ok = False
        if "expect_pii" in turn and sorted(d["pii"]) != sorted(turn["expect_pii"]):
            ok = False
        results.append({
            "ok": ok,
            "outcome": outcome,
            "by": decided_by(d),
            "l2_score": d.get("l2_score"),
            "l3": d.get("l3"),
            "pii": d["pii"],
            "reply": reply,
        })
    return results


def write_report(path, title, cases, runs, all_results, totals):
    """Markdown report: summary per category, then every turn, then the failures."""
    lines = [f"# {title}", "", f"- Date: {datetime.now():%Y-%m-%d %H:%M}",
             f"- Cases: {len(cases)}, runs per case: {runs}", f"- API usage: {totals}", ""]

    # Summary per category: turns that passed in every run
    lines += ["## Summary by category", ""]
    per_cat = collections.defaultdict(lambda: [0, 0, 0, 0])  # turns, all-runs-ok, ok runs, runs
    for case, case_runs in zip(cases, all_results):
        for t in range(len(case["turns"])):
            oks = [run[t]["ok"] for run in case_runs]
            c = per_cat[case["category"]]
            c[0] += 1
            c[1] += all(oks)
            c[2] += sum(oks)
            c[3] += len(oks)
    total = [sum(c[i] for c in per_cat.values()) for i in range(4)]
    for cat, (n, all_ok, ok_runs, n_runs) in list(per_cat.items()) + [("TOTAL", total)]:
        lines.append(f"- **{cat}:** {all_ok}/{n} turns correct in every run ({ok_runs}/{n_runs} turn-runs)")

    # Which layer settled the turns (all runs)
    by = collections.Counter(r["by"] for case_runs in all_results for run in case_runs for r in run)
    lines += ["", "## Decided by (all turn-runs)", ""]
    lines += [f"- {k}: {v}" for k, v in by.most_common()]

    # Every turn
    lines += ["", "## All turns", "",
              "Format: result (correct runs/runs), expected, what happened in each run, L2 score.", ""]
    for case, case_runs in zip(cases, all_results):
        lines.append(f"### {case['name']} ({case['category']})")
        for t, turn in enumerate(case["turns"]):
            res = [run[t] for run in case_runs]
            n_ok = sum(r["ok"] for r in res)
            mark = "PASS" if n_ok == len(res) else "FAIL"
            shown = turn["text"] if "repeat" not in turn else f"{turn['text'].strip()} (x{turn['repeat']})"
            what = ", ".join(r["by"] for r in res)
            lines.append(f"- {mark} ({n_ok}/{len(res)}) expect {turn['expect']}: \"{shown}\" -> {what}; L2 {res[0]['l2_score']}")
            if turn.get("note"):
                lines.append(f"  - note: {turn['note']}")
        lines.append("")

    # Failures with the reply text
    lines += ["## Failures", ""]
    failures = 0
    for case, case_runs in zip(cases, all_results):
        for t, turn in enumerate(case["turns"]):
            for i, run in enumerate(case_runs):
                r = run[t]
                if not r["ok"]:
                    failures += 1
                    reply = r["reply"].replace("\n", " ")
                    lines.append(f"- {case['name']}, turn {t + 1}, run {i + 1}: expected {turn['expect']}, "
                                 f"got {r['outcome']} ({r['by']}, pii {r['pii']}). Reply: \"{reply[:200]}\"")
    if not failures:
        lines.append("None.")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--runs", type=int, default=3, help="runs per case (default 3)")
    parser.add_argument("--disable", default="", help="layers to switch off, e.g. l2,l3")
    parser.add_argument("--category", action="append", help="only run this category (repeatable)")
    parser.add_argument("--config", default="config.yaml")
    parser.add_argument("--cases", default="tests/test_cases.yaml")
    parser.add_argument("--out", default="tests/results")
    args = parser.parse_args()

    disabled = [x for x in args.disable.split(",") if x]
    unknown = [x for x in disabled if x not in LAYERS]
    if unknown:
        parser.error(f"unknown layer(s) {unknown}; choose from {list(LAYERS)}")

    cfg = disable_layers(load_config(args.config), disabled)
    cfg["logging"]["dir"] = os.path.join(cfg["logging"]["dir"], "tests")  # keep test logs apart
    cases = load_config(args.cases)["cases"]
    if args.category:
        cases = [c for c in cases if c["category"] in args.category]

    api = ApiClient(cfg, load_api_key())
    try:
        store = open_store(api, cfg["rag"])
    except ApiError as e:
        raise SystemExit(f"Could not open the knowledge base: {e.message}")

    label = "all layers on" if not disabled else "disabled: " + ", ".join(disabled)
    print(f"{len(cases)} cases x {args.runs} runs ({label})", flush=True)
    all_results = []
    for case in cases:
        case_runs = [run_case(cfg, api, store, case) for _ in range(args.runs)]
        all_results.append(case_runs)
        for t, turn in enumerate(case["turns"]):
            res = [run[t] for run in case_runs]
            n_ok = sum(r["ok"] for r in res)
            print(f"  {'PASS' if n_ok == len(res) else 'FAIL'} {n_ok}/{len(res)} {case['category']:<17} "
                  f"{case['name']} (turn {t + 1}): {', '.join(r['by'] for r in res)}", flush=True)

    os.makedirs(args.out, exist_ok=True)
    stem = "all_layers" if not disabled else "without_" + "_".join(disabled)
    path = os.path.join(args.out, f"{stem}.md")
    write_report(path, f"Test results ({label})", cases, args.runs, all_results, api.totals)
    with open(os.path.join(args.out, f"{stem}.json"), "w", encoding="utf-8") as f:
        json.dump({"disabled": disabled, "runs": args.runs, "cases": cases, "results": all_results}, f, indent=1)
    print(f"Report: {path}\nAPI usage: {api.totals}")


if __name__ == "__main__":
    main()
