"""Measured synthetic extraction benchmarks; prints JSON without manuscript content."""

import hashlib
import json
import re
import tempfile
import time
import tracemalloc
import uuid
from collections import Counter
from pathlib import Path

from manuproof.parsing.orchestrator import extract_document

from tests.test_parsing import structured_docx, two_column_pdf


def token_score(expected: str, observed: str) -> dict[str, float]:
    gold = Counter(re.findall(r"\w+", expected.lower()))
    actual = Counter(re.findall(r"\w+", observed.lower()))
    matched = sum((gold & actual).values())
    precision = matched / sum(actual.values()) if actual else 0.0
    recall = matched / sum(gold.values()) if gold else 0.0
    return {"precision": round(precision, 4), "recall": round(recall, 4), "f1": round(2 * precision * recall / (precision + recall), 4) if precision + recall else 0.0}


def set_score(expected: set[str], observed: set[str]) -> dict[str, float]:
    precision = len(expected & observed) / len(observed) if observed else 0.0
    recall = len(expected & observed) / len(expected) if expected else 0.0
    return {"precision": round(precision, 4), "recall": round(recall, 4)}


def reading_order(text: str) -> float:
    markers = [f"LEFT {i}" for i in range(1, 9)] + [f"RIGHT {i}" for i in range(1, 9)]
    positions = [text.find(marker) for marker in markers]
    pairs = [(i, j) for i in range(len(markers)) for j in range(i + 1, len(markers))]
    return round(sum(positions[i] >= 0 and positions[j] >= 0 and positions[i] < positions[j] for i, j in pairs) / len(pairs), 4)


def measure(data: bytes, file_format: str) -> tuple[object, dict]:
    with tempfile.TemporaryDirectory() as directory:
        source = Path(directory) / f"benchmark.{file_format}"
        source.write_bytes(data)
        tracemalloc.start()
        start = time.perf_counter()
        document = extract_document(source, file_format, str(uuid.uuid4()), str(uuid.uuid4()), hashlib.sha256(data).hexdigest())
        latency_ms = round((time.perf_counter() - start) * 1000, 1)
        _, peak_python = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        return document, {"latency_ms": latency_ms, "peak_python_allocations_mib": round(peak_python / 1024 / 1024, 2)}


def main() -> None:
    pdf, pdf_perf = measure(two_column_pdf(), "pdf")
    docx, docx_perf = measure(structured_docx(), "docx")
    pdf_text = "\n".join(block.original_text for block in pdf.blocks)
    docx_text = "\n".join(block.original_text for block in docx.blocks)
    expected_pdf = "Synthetic Two Column Study 1 INTRODUCTION " + " ".join(
        f"LEFT {i} evaluates a synthetic sample" + (" [1, 3-4] (Smith, 2020)" if i == 3 else "") for i in range(1, 9)
    ) + " " + " ".join(f"RIGHT {i} reports a separate result" for i in range(1, 9)) + ' REFERENCES [1] A. Smith, "Synthetic Study", 2020. doi:10.1234/synthetic.2020'
    expected_docx = 'Synthetic DOCX Study Abstract A formatted result [1] (Smith, 2020). Methods Metric 0.95 Equation: x=1 References [1] A. Smith, "Synthetic Study", 2020. doi:10.1234/synthetic.2020'
    report = {
        "fixtures": "synthetic, generated locally",
        "pdf": {
            **pdf_perf,
            "text_token_score": token_score(expected_pdf, pdf_text),
            "reading_order_pair_accuracy": reading_order(pdf_text),
            "section_score": set_score({"introduction", "references"}, {section.kind for section in pdf.sections}),
            "citation_score": set_score({"[1, 3-4]", "(Smith, 2020)"}, {citation.raw for citation in pdf.citations}),
            "anchor_quote_accuracy": round(sum(citation.anchor.quote == citation.raw and bool(citation.anchor.boxes) for citation in pdf.citations) / max(len(pdf.citations), 1), 4),
        },
        "docx": {
            **docx_perf,
            "text_token_score": token_score(expected_docx, docx_text),
            "section_score": set_score({"abstract", "methodology", "references"}, {section.kind for section in docx.sections}),
            "citation_score": set_score({"[1]", "(Smith, 2020)"}, {citation.raw for citation in docx.citations}),
            "anchor_quote_accuracy": round(sum(citation.anchor.quote == citation.raw and citation.anchor.source_path is not None for citation in docx.citations) / max(len(docx.citations), 1), 4),
        },
        "memory_scope": "tracemalloc peak Python allocations only; native allocator and whole-process RSS not included",
    }
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
