"""Combine model benchmark JSON files into finetune/results.md."""

import json
from pathlib import Path
from typing import Any


ROOT_DIR = Path(__file__).resolve().parents[1]
RESULTS_DIR = ROOT_DIR / "finetune" / "results"
OUTPUT_PATH = ROOT_DIR / "finetune" / "results.md"


def main() -> None:
    result_files = sorted(RESULTS_DIR.glob("*.json"))
    if not result_files:
        raise FileNotFoundError(
            f"No benchmark result JSON files found in {RESULTS_DIR}."
        )

    results = [
        result
        for path in result_files
        for result in _read_results(path)
    ]
    if not results:
        raise ValueError(f"No model results found in JSON files under {RESULTS_DIR}.")
    table_rows = [
        "| Model | Accuracy | Average latency | Cost per 1,000 requests | Size |",
        "|---|---:|---:|---:|---|",
    ]
    for result in results:
        accuracy = result.get("accuracy")
        latency = result.get("avg_latency_ms")
        cost = result.get("cost_per_1000_requests_usd")
        size = str(result.get("model_size", "Not reported")).replace("|", "\\|")
        if accuracy is None or latency is None or cost is None:
            raise ValueError(
                f"Result for {result.get('model', 'unknown')} is missing "
                "accuracy, avg_latency_ms, or cost_per_1000_requests_usd."
            )
        model = str(result.get("model", "Unknown model")).replace("|", "\\|")
        table_rows.append(
            f"| {model} | {float(accuracy):.1%} | {float(latency):.1f} ms | "
            f"${float(cost):.6f} | {size} |"
        )

    report = "\n".join(
        [
            "# Fine-Tuning and Model Benchmark Results",
            "",
            *table_rows,
            "",
            "## When to use the fine-tuned model vs RAG vs a large API model",
            "",
            "- **Fine-tuned classifier:** use for bounded intent routing when its held-out "
            "accuracy, latency, and cost are acceptable. It must not create factual "
            "answers or authorize order actions.",
            "- **RAG:** use for company policies and product facts; retrieve approved "
            "sources and cite them. Return “I don't know” when evidence is insufficient.",
            "- **Large API model:** use when language understanding or synthesis exceeds "
            "the classifier's scope, or as a monitored fallback. Keep tool execution "
            "behind server-side validation.",
            "",
            "API cost uses the free-tier $0 default. Set the documented price environment "
            "variables in `finetune/benchmark_api.py` for paid-equivalent estimates.",
            "",
        ]
    )
    OUTPUT_PATH.write_text(report, encoding="utf-8")
    print(f"Wrote {OUTPUT_PATH} from {len(results)} result file(s).")


def _read_results(path: Path) -> list[dict[str, Any]]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise ValueError(f"Invalid benchmark JSON: {path}") from error
    if isinstance(data, dict):
        return [data]
    if isinstance(data, list) and all(isinstance(item, dict) for item in data):
        return data
    raise ValueError(f"Benchmark JSON must contain an object or array of objects: {path}")


if __name__ == "__main__":
    main()
