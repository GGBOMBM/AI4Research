from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.config import settings  # noqa: E402
from app.services.search import SearchService  # noqa: E402


def _title_hit(expected: str, papers: list[dict[str, Any]]) -> bool:
    needle = expected.casefold().strip()
    return any(needle in str(paper.get("title") or "").casefold() for paper in papers)


async def evaluate_case(case: dict[str, Any], target_papers: int) -> dict[str, Any]:
    service = SearchService(settings)
    papers, warnings = await service.search(
        list(case.get("queries") or []),
        list(case.get("keywords") or []),
        target_papers=target_papers,
    )
    expected = [str(item) for item in case.get("expected_titles") or []]
    hits = [item for item in expected if _title_hit(item, papers)]
    source_counts: dict[str, int] = {}
    for paper in papers:
        for source in paper.get("sources") or ["unknown"]:
            source_counts[str(source)] = source_counts.get(str(source), 0) + 1
    return {
        "id": case.get("id"),
        "question": case.get("question"),
        "candidate_count": len(papers),
        "expected_count": len(expected),
        "hits": hits,
        "expected_title_recall": len(hits) / len(expected) if expected else None,
        "source_counts": source_counts,
        "warnings": warnings,
    }


async def main() -> int:
    parser = argparse.ArgumentParser(description="Run the local retrieval benchmark.")
    parser.add_argument(
        "--cases",
        default=str(Path(__file__).with_name("retrieval_benchmark.json")),
        help="Path to a benchmark JSON file.",
    )
    parser.add_argument("--target-papers", type=int, default=20)
    parser.add_argument("--output", help="Optional report path.")
    args = parser.parse_args()

    cases = json.loads(Path(args.cases).read_text(encoding="utf-8"))
    results = []
    for case in cases:
        result = await evaluate_case(case, args.target_papers)
        results.append(result)
        recall = result["expected_title_recall"]
        print(
            f"{result['id']}: candidates={result['candidate_count']} "
            f"expected_recall={recall:.2f}" if recall is not None else
            f"{result['id']}: candidates={result['candidate_count']} expected_recall=n/a"
        )
    recalls = [
        result["expected_title_recall"]
        for result in results
        if result["expected_title_recall"] is not None
    ]
    report = {
        "case_count": len(results),
        "mean_expected_title_recall": sum(recalls) / len(recalls) if recalls else None,
        "results": results,
        "model": {
            "embedding": settings.embedding_model,
            "rerank": settings.rerank_model,
            "search_timeout_seconds": settings.search_timeout_seconds,
        },
    }
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output:
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(text + "\n", encoding="utf-8")
        print(f"report written to {output}")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
