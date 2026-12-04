"""Measure retrieval quality without calling the LLM (free and fast).

Usage (from the backend/ folder, after uploading the documents the dataset refers to):

    python -m eval.run_eval --email you@example.com --dataset eval/company_eval.json
    python -m eval.run_eval --email you@example.com --dataset eval/company_eval.json --with-rerank --k 3
    python -m eval.run_eval --email you@example.com --dataset eval/company_eval.json --with-mmr --k 3
    python -m eval.run_eval --email you@example.com --dataset eval/company_eval.json --with-rerank --show-misses

Each dataset item says which document holds the answer and which text must appear in a
retrieved chunk for it to count as relevant:

    {
      "question": "...",
      "document": "file.pdf",
      "must_contain_all": ["INV-2041", "Acme"],   # every one of these must appear (strict, recommended)
      "must_contain": ["paid", "settled"]         # at least one of these must appear (loose, optional)
    }

Set "skip_retrieval": true on broad questions ("summarize...", "what are the risks...") that
have no single answer chunk. They are excluded from these metrics and should be judged
end-to-end with the LLM instead.

Metrics (for the top-k chunks):
  hit rate  share of questions where at least one relevant chunk was retrieved
  MRR       mean of 1/rank of the first relevant chunk (rewards putting it first)
"""
import argparse
import json
import time
from pathlib import Path

from sqlalchemy import select

from app.db import SessionLocal
from app.models import User
from app.services.retrieval import retrieve


def is_relevant(hit, item: dict) -> bool:
    if hit.filename != item["document"]:
        return False

    content = hit.content.lower()
    all_needles = [s.lower() for s in item.get("must_contain_all", [])]
    any_needles = [s.lower() for s in item.get("must_contain", [])]

    if all_needles and not all(n in content for n in all_needles):
        return False
    if any_needles and not any(n in content for n in any_needles):
        return False
    return True


def evaluate(
    db,
    user_id: int,
    items: list[dict],
    mode: str,
    rerank: bool,
    mmr: bool,
    k: int,
    show_misses: bool = False,
) -> dict:
    hits_found, reciprocal_ranks, elapsed = 0, [], 0.0
    label = mode + ("+rerank" if rerank else "") + ("+mmr" if mmr else "")

    for item in items:
        started = time.perf_counter()
        hits = retrieve(db, user_id, item["question"], mode=mode, top_k=k, rerank=rerank, mmr=mmr)
        elapsed += time.perf_counter() - started

        rank = next((i for i, h in enumerate(hits, start=1) if is_relevant(h, item)), None)
        hits_found += rank is not None
        reciprocal_ranks.append(1 / rank if rank else 0.0)

        if rank is None and show_misses:
            print(f"  MISS [{label}] {item['question'][:70]}")
            for h in hits:
                print(f"       - {h.filename}: {h.content[:80]!r}")

    n = len(items)
    return {"hit_rate": hits_found / n, "mrr": sum(reciprocal_ranks) / n, "ms": 1000 * elapsed / n}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--email", required=True, help="account that owns the uploaded documents")
    parser.add_argument("--dataset", default="eval/sample_eval.json")
    parser.add_argument("--k", type=int, default=3, help="how many chunks to retrieve per question")
    parser.add_argument("--with-rerank", action="store_true", help="also test hybrid + cross-encoder reranking")
    parser.add_argument("--with-mmr", action="store_true", help="also test hybrid + maximal marginal relevance")
    parser.add_argument("--show-misses", action="store_true", help="print what each method retrieved for missed questions")
    args = parser.parse_args()

    all_items = json.loads(Path(args.dataset).read_text(encoding="utf-8"))
    items = [i for i in all_items if not i.get("skip_retrieval")]
    skipped = len(all_items) - len(items)
    if not items:
        raise SystemExit("No questions left to evaluate (all are marked skip_retrieval).")

    configs = [("vector", False, False), ("keyword", False, False), ("hybrid", False, False)]
    if args.with_rerank:
        configs.append(("hybrid", True, False))
    if args.with_mmr:
        configs.append(("hybrid", False, True))
    if args.with_rerank and args.with_mmr:
        configs.append(("hybrid", True, True))

    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == args.email.strip().lower()))
        if user is None:
            raise SystemExit(f"No account found for {args.email}")

        print(f"{len(items)} questions, top-{args.k} chunks each" + (f" ({skipped} skipped)" if skipped else "") + "\n")
        print(f"{'method':<22}{'hit rate':>10}{'MRR':>8}{'ms/query':>10}")
        for mode, rerank, mmr in configs:
            r = evaluate(db, user.id, items, mode, rerank, mmr, args.k, args.show_misses)
            label = mode + (" + rerank" if rerank else "") + (" + MMR" if mmr else "")
            print(f"{label:<22}{r['hit_rate']:>10.2f}{r['mrr']:>8.2f}{r['ms']:>10.1f}")


if __name__ == "__main__":
    main()