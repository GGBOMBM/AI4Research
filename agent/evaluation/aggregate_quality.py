from __future__ import annotations

import argparse
import json
from pathlib import Path
from statistics import mean
from typing import Any


def _result_files(paths: list[str]) -> list[Path]:
    files: list[Path] = []
    for raw in paths:
        path = Path(raw)
        if path.is_dir():
            files.extend(sorted(path.glob("*.json")))
        elif path.exists():
            files.append(path)
    return files


def main() -> int:
    parser = argparse.ArgumentParser(description="Aggregate quality_metrics from task result JSON files.")
    parser.add_argument("paths", nargs="+", help="Result JSON files or directories.")
    parser.add_argument("--output", help="Optional aggregate JSON path.")
    args = parser.parse_args()

    rows: list[dict[str, Any]] = []
    for path in _result_files(args.paths):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        metrics = payload.get("quality_metrics")
        if not isinstance(metrics, dict):
            continue
        rows.append(
            {
                "file": str(path),
                "task_id": payload.get("task_id"),
                "quality_metrics": metrics,
            }
        )

    numeric_keys = sorted(
        {
            key
            for row in rows
            for key, value in row["quality_metrics"].items()
            if isinstance(value, (int, float)) and not isinstance(value, bool)
        }
    )
    averages = {
        key: mean(
            row["quality_metrics"][key]
            for row in rows
            if isinstance(row["quality_metrics"].get(key), (int, float))
        )
        for key in numeric_keys
    }
    report = {
        "task_count": len(rows),
        "averages": averages,
        "tasks": rows,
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
    raise SystemExit(main())
