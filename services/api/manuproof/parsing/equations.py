"""Conservative equation-region identification."""

import re

from manuproof.parsing.models import LocatedElement, TextBlock

NUMBERED_EQUATION = re.compile(r"[=∑∫≤≥±√]\s*.+\(\d+\)\s*$")


def detect_pdf_equations(blocks: list[TextBlock]) -> list[LocatedElement]:
    equations: list[LocatedElement] = []
    for block in blocks:
        if block.page_index is None or not NUMBERED_EQUATION.search(block.original_text):
            continue
        equations.append(LocatedElement(
            id=f"equation_{len(equations) + 1}", kind="candidate_pdf_equation",
            block_id=block.id, page_index=block.page_index, box=block.box,
        ))
    return equations
