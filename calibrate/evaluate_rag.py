"""Evaluate RAG retrieval with the labelled questions in calibration.yaml.

For each question, finds the rank of the first chunk from an expected file
(1 = top result) among the top 10 retrieved. The search text is the same one
the chatbot would use: follow-ups go through the real query rewrite. Prints
hit rates for k = 1, 3, 5 and 10, the context size each k adds, and the best
scores, so chunk_size, top_k and a possible minimum score can be chosen from
measurements (the Week 10 tutorial's chunking experiment and Experiment A).

Usage (from the project root):
  python -m calibrate.evaluate_rag                             # the real store (config.yaml settings)
  python -m calibrate.evaluate_rag --chunk-sizes 256 512 1024 # compare chunk sizes
Other sizes are built in temporary folders (about 35 s and 110k embedding
tokens each) and deleted afterwards; the real chroma_db/ is never changed.

THIS IS A CALIBRATION TEST.
"""

import argparse
import os
import tempfile

from api_client import load_config, load_api_key, ApiClient
from chatbot import Chatbot
from knowledge_base import build_store, open_store, retrieve

KS = [1, 3, 5, 10]  # top_k values to report; one search with the largest covers all


def search_text(bot, item):
    """The text the chatbot would search with (rewritten for follow-ups)."""
    bot.history = [{"role": "user", "content": item["previous"]}] if "previous" in item else []
    return bot._search_query(item["question"], {})


def evaluate(bot, store, questions):
    """Search for every question once (k = 10) and record where the first
    expected file appears (rank 1 = top result, None = not in the top 10)."""
    rows = []
    for item in questions:
        query = search_text(bot, item)
        results = retrieve(store, query, max(KS))
        files = [os.path.basename(chunk.metadata["file"]) for chunk, _score in results]
        rank = next((i + 1 for i, f in enumerate(files) if f in item["expected"]), None)
        rows.append({"item": item, "query": query, "results": results, "files": files, "rank": rank})
    return rows


def print_details(rows):
    """One line per question: rank, best score, question, top 3 files."""
    for row in rows:
        item = row["item"]
        if not item["expected"]:
            status = "none"  # not covered: there is no right file
        else:
            status = f"rank {row['rank']}" if row["rank"] else "MISS"
        top3 = ", ".join(f.removesuffix(".txt") for f in row["files"][:3])
        label = item["question"] + (" (follow-up)" if "previous" in item else "")
        print(f"  {status:<7} best {row['results'][0][1]:.3f}  {label[:58]:<58} top 3: {top3}")
        if row["query"] != item["question"]:
            print(f"  {'':<18}searched as: {row['query']}")


def summarise(rows):
    """Hit rates, context size per k, and best-score ranges."""
    answerable = [r for r in rows if r["item"]["expected"]]
    uncovered = [r for r in rows if not r["item"]["expected"]]
    hits = {k: sum(1 for r in answerable if r["rank"] and r["rank"] <= k) for k in KS}
    # extra context per answer, averaged, using the chars / 4 token estimate
    context = {k: sum(len(c.page_content) for r in rows for c, _ in r["results"][:k]) // 4 // len(rows)
               for k in KS}
    best_ok = [r["results"][0][1] for r in answerable]
    best_none = [r["results"][0][1] for r in uncovered]
    return {"n": len(answerable), "hits": hits, "context": context,
            "best_ok": (min(best_ok), max(best_ok)),
            "best_none": (min(best_none), max(best_none)) if best_none else None}


def print_summary(s):
    print(f"  hit rate ({s['n']} answerable questions): "
          + "   ".join(f"k={k}: {s['hits'][k]}/{s['n']}" for k in KS))
    print("  extra context per answer: " + "   ".join(f"k={k}: ~{s['context'][k]} tokens" for k in KS))
    line = f"  best score: answerable {s['best_ok'][0]:.3f}-{s['best_ok'][1]:.3f}"
    if s["best_none"]:
        line += f" | not covered {s['best_none'][0]:.3f}-{s['best_none'][1]:.3f}"
    print(line)


def main():
    parser = argparse.ArgumentParser(description="Evaluate RAG retrieval.")
    parser.add_argument("--config", default="config.yaml")
    parser.add_argument("--calibration", default="calibrate/calibration.yaml")
    parser.add_argument("--chunk-sizes", type=int, nargs="+",
                        help="compare these chunk sizes (overlap = size / 8, like 512 / 64)")
    args = parser.parse_args()

    cfg = load_config(args.config)
    questions = load_config(args.calibration)["rag"]
    api = ApiClient(cfg, load_api_key())
    real_size = cfg["rag"]["chunk_size"]
    sizes = args.chunk_sizes or [real_size]

    summaries = []
    for size in sizes:
        print(f"\n=== chunk_size {size}")
        if size == real_size:
            store = open_store(api, cfg["rag"])  # the real store, no rebuild
            summaries.append((size, store._collection.count(), run(api, cfg, store, questions)))
        else:
            with tempfile.TemporaryDirectory() as folder:  # deleted when the block ends
                print(f"  building a temporary store in {folder} ...")
                rag = dict(cfg["rag"], chunk_size=size, chunk_overlap=size // 8, persist_dir=folder)
                store = build_store(api, rag)
                summaries.append((size, store._collection.count(), run(api, cfg, store, questions)))

    if len(summaries) > 1:
        print("\n=== comparison")
        for size, chunks, s in summaries:
            print(f"chunk_size {size} ({chunks} chunks):")
            print_summary(s)
    print(f"\nAPI calls: {api.totals['calls']}, tokens: {api.totals['prompt_tokens']} in / "
          f"{api.totals['completion_tokens']} out")


def run(api, cfg, store, questions):
    """Evaluate one store, print the details and summary, return the summary."""
    rows = evaluate(Chatbot(cfg, api, store), store, questions)
    print_details(rows)
    summary = summarise(rows)
    print_summary(summary)
    return summary


if __name__ == "__main__":
    main()
