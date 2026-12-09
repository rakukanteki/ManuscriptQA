"""Entity-level evaluation on synthetic ground truth, independent of parser rules."""

import argparse
import hashlib
import json
import re
import tempfile
import time
import tracemalloc
import uuid
from collections import Counter
from pathlib import Path

from manuproof.parsing.models import StructuredDocument
from manuproof.parsing.orchestrator import extract_document

from tests.fixtures.parsing_benchmark_cases import make_case

GROUND_TRUTH = Path(__file__).resolve().parents[1] / "docs" / "benchmarks" / "ground_truth.json"


def _identifier(value: str | None) -> str:
    if value is None:
        return ""
    value = re.sub(r"\([a-z]\)$", "", value.strip(), flags=re.IGNORECASE)
    return value.upper()


def _score(expected: Counter, predicted: Counter) -> dict[str, float | int]:
    tp = sum((expected & predicted).values())
    fp = sum((predicted - expected).values())
    fn = sum((expected - predicted).values())
    precision = tp / (tp + fp) if tp + fp else 1.0 if not expected else 0.0
    recall = tp / (tp + fn) if tp + fn else 1.0
    return {
        "tp": tp, "fp": fp, "fn": fn,
        "precision": round(precision, 4), "recall": round(recall, 4),
        "f1": round(2 * precision * recall / (precision + recall), 4) if precision + recall else 0.0,
        "absolute_count_error": abs(sum(predicted.values()) - sum(expected.values())),
    }


def _run(case_id: str, data: bytes, file_format: str) -> tuple[StructuredDocument, dict]:
    with tempfile.TemporaryDirectory() as temp:
        source = Path(temp) / f"{case_id}.{file_format}"
        source.write_bytes(data)
        tracemalloc.start()
        started = time.perf_counter()
        document = extract_document(source, file_format, str(uuid.uuid4()), str(uuid.uuid4()), hashlib.sha256(data).hexdigest())
        latency = (time.perf_counter() - started) * 1000
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
    return document, {"latency_ms": round(latency, 1), "peak_python_allocations_mib": round(peak / 1024 / 1024, 2)}


def _predicted(case: dict, document: StructuredDocument) -> dict[str, Counter]:
    references = {entry.number: entry.doi for entry in document.bibliography if entry.number is not None and entry.doi}
    by_id = {entry.id: entry.doi for entry in document.bibliography}
    cited = set()
    individual = Counter()
    for citation in document.citations:
        if citation.reference_ids:
            for reference_id in citation.reference_ids:
                key = by_id.get(reference_id) or f"unresolved:{reference_id}"
                cited.add(key)
                individual[key] += 1
        elif citation.reference_numbers:
            for number in citation.reference_numbers:
                key = references.get(number, f"unresolved:{number}")
                cited.add(key)
                individual[key] += 1
        else:
            for marker in citation.unresolved_markers:
                key = f"unresolved:{marker}"
                cited.add(key)
                individual[key] += 1
    tables = Counter()
    unlabeled = 0
    for table in document.tables:
        if table.label:
            tables[_identifier(table.label)] += 1
        else:
            unlabeled += 1
            tables[f"unlabeled:p{(table.page_index or 0) + 1}:matrix{unlabeled}"] += 1
    return {
        "citation_groups": Counter((item.raw, item.anchor.page_index) for item in document.citations),
        "bibliography": Counter(item.doi or f"unresolved:{item.id}" for item in document.bibliography),
        "figures": Counter(_identifier(item.label) or f"unlabeled:{item.id}" for item in document.figures),
        "tables": tables,
        "unique_cited_references": Counter(cited),
        "individual_reference_occurrences": individual,
        "sections": Counter(item.title.strip().lower() for item in document.sections),
    }


def _expected(case: dict) -> dict[str, Counter]:
    return {
        "citation_groups": Counter((item["raw"], item["page"]) for item in case["citations"]),
        "bibliography": Counter(case["references"]),
        "figures": Counter(_identifier(item["id"]) for item in case["figures"]),
        "tables": Counter(_identifier(item["id"]) for item in case["tables"]),
        "unique_cited_references": Counter({key for item in case["citations"] for key in item["reference_keys"]}),
        "individual_reference_occurrences": Counter(key for item in case["citations"] for key in item["reference_keys"]),
        "sections": Counter(item["title"].strip().lower() for item in case["sections"]),
    }


def _anchor_accuracy(case: dict, document: StructuredDocument) -> dict[str, int | float]:
    expected = case["citations"]
    matching = 0
    for item in expected:
        for citation in document.citations:
            if citation.raw != item["raw"] or citation.anchor.page_index != item["page"]:
                continue
            block = next((block for block in document.blocks if block.id == citation.anchor.block_id), None)
            if block is None or item["source"] not in block.original_text:
                continue
            anchor = citation.anchor
            if anchor.quote != item["raw"]:
                continue
            if item["page"] is not None:
                if not anchor.boxes:
                    continue
                if item.get("column") == "left" and any(box.x0 > document.pages[item["page"]].width / 2 for box in anchor.boxes):
                    continue
            elif not anchor.source_path:
                continue
            matching += 1
            break
    return {"matched": matching, "expected": len(expected), "accuracy": round(matching / len(expected), 4) if expected else 1.0}


def evaluate() -> dict:
    truth = json.loads(GROUND_TRUTH.read_text(encoding="utf-8"))
    results = []
    total_expected = {name: Counter() for name in _expected(truth["cases"][0])}
    total_predicted = {name: Counter() for name in total_expected}
    for case in truth["cases"]:
        data, file_format = make_case(case["id"])
        assert file_format == case["format"]
        document, performance = _run(case["id"], data, file_format)
        gold, predicted = _expected(case), _predicted(case, document)
        scores = {name: _score(gold[name], predicted[name]) for name in gold}
        for name in gold:
            total_expected[name].update({(case["id"], key): count for key, count in gold[name].items()})
            total_predicted[name].update({(case["id"], key): count for key, count in predicted[name].items()})
        results.append({
            "id": case["id"], "split": case["split"], "format": file_format,
            **performance, "scores": scores, "anchor": _anchor_accuracy(case, document),
            "expected_counts": {name: sum(values.values()) for name, values in gold.items()},
            "predicted_counts": {name: sum(values.values()) for name, values in predicted.items()},
            "predicted_keys": {name: [str(key) for key in values.elements()] for name, values in predicted.items()},
        })
    return {
        "dataset_size": len(results), "cases": results,
        "overall": {name: _score(total_expected[name], total_predicted[name]) for name in total_expected},
        "memory_scope": "tracemalloc peak Python allocations; native and process RSS are not included",
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = evaluate()
    output = json.dumps(report, indent=2, ensure_ascii=False)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(output + "\n", encoding="utf-8")
    else:
        print(output)


if __name__ == "__main__":
    main()
