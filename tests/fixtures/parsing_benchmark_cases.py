"""Ten small, synthetic manuscripts for entity-level extraction evaluation.

These are style-inspired fixtures, not publisher templates or real manuscripts.
Ground truth is maintained separately in docs/benchmarks/ground_truth.json.
"""

import base64
import io

from docx import Document
from reportlab.pdfgen import canvas

PDF_CASES = {
    "ieee_double": {
        "title": "Synthetic IEEE Double Column Study", "heading": "1 INTRODUCTION", "double": True,
        "left": ["Method A follows [1, 3-4].", "A repeat experiment confirms [1].", "Fig. 1: System architecture", "FIGURE 2. Validation panels", "TABLE I. Baseline scores"],
        "right": ["Further details appear in Fig. 1.", "TABLE II. Ablation scores", "REFERENCES", '[1] A. Lee, "Method A", 2020. doi:10.1000/ieee.1', '[3] B. Ray, "Method B", 2021. doi:10.1000/ieee.3', '[4] C. Kim, "Method C", 2022. doi:10.1000/ieee.4'],
    },
    "journal_single": {
        "title": "Synthetic Single Column Journal", "heading": "Introduction", "double": False,
        "left": ["We follow (Smith, 2020) and (Doe & Ray, 2021).", "Figure 1. Sample pipeline", "Table 1. Accuracy by group", "References", "Smith, A. (2020). Sample pipeline. doi:10.1000/journal.1", "Doe, B. and Ray, C. (2021). Group scores. doi:10.1000/journal.2"],
        "right": [],
    },
    "elsevier_style": {
        "title": "Synthetic Elsevier Style Article", "heading": "1. Introduction", "double": True,
        "left": ["Comparison uses [2].", "Fig. 1(a): Input panel", "Fig. 1(b): Output panel", "Table 1: Comparison results"],
        "right": ["Fig. 1 shows both panels.", "References", '[2] D. Moss, "Panels", 2019. doi:10.1000/elsevier.2'],
    },
    "springer_supplement": {
        "title": "Synthetic Springer Style Study", "heading": "Background", "double": False,
        "left": ["Supplementary data follow (Chen et al., 2019).", "Supplementary Figure S1. Validation image", "Supplementary Table S1. Validation values", "References", "Chen, L. et al. (2019). Supplementary study. doi:10.1000/springer.1"],
        "right": [],
    },
    "ieee_roman_table": {
        "title": "Synthetic IEEE Table Study", "heading": "II. METHODS", "double": True,
        "left": ["As described in [2], measurements follow.", "TABLE IV", "MODEL COMPARISON", "Model Accuracy", "A 0.91", "B 0.93", "Fig. 3. Measurement diagram"],
        "right": ["References", '[2] E. Vale, "Measurement", 2023. doi:10.1000/ieee.2'],
    },
    "borderless_table": {
        "title": "Synthetic Borderless Table Study", "heading": "Results", "double": False,
        "left": ["The uncaptioned matrix is below."], "right": [],
        "table_rows": [("Model", "Accuracy", "Latency"), ("A", "0.91", "12"), ("B", "0.94", "15")],
    },
    "bracket_context": {
        "title": "Synthetic Bracket Context Study", "heading": "Methods", "double": False,
        "left": ["Values in range [0, 1] were normalized.", "The method follows [1].", "Equation (1) defines the score.", "References", '[1] F. Park, "Scaling", 2022. doi:10.1000/bracket.1'],
        "right": [],
    },
    "multiline_captions": {
        "title": "Synthetic Multiline Caption Study", "heading": "Results", "double": False,
        "left": ["The experiment extends [2].", "Figure 4: Multi-panel evaluation", "across two independent cohorts", "TABLE III", "COMPARISON ACROSS DATASETS", "References", '[2] G. West, "Evaluation", 2021. doi:10.1000/multi.2'],
        "right": [],
    },
}

PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9Y9VlX8AAAAASUVORK5CYII=")


def _pdf(spec: dict) -> bytes:
    output = io.BytesIO()
    page = canvas.Canvas(output, pagesize=(612, 792))
    page.setFont("Helvetica-Bold", 16)
    page.drawString(55, 745, spec["title"])
    page.setFont("Helvetica-Bold", 11)
    page.drawString(55, 705, spec["heading"])
    page.setFont("Helvetica", 9)
    for index, line in enumerate(spec["left"]):
        page.drawString(55, 670 - index * 28, line)
    for index, line in enumerate(spec["right"]):
        page.drawString(325, 670 - index * 28, line)
    if "table_rows" in spec:
        for row_index, row in enumerate(spec["table_rows"]):
            for column_index, value in enumerate(row):
                page.drawString(55 + column_index * 120, 570 - row_index * 24, value)
    page.showPage()
    page.save()
    return output.getvalue()


def _docx(case_id: str) -> bytes:
    document = Document()
    if case_id == "docx_ieee":
        document.add_paragraph("Synthetic DOCX IEEE Manuscript", style="Title")
        document.add_heading("1 Introduction", 1)
        document.add_paragraph("Prior work [1, 3–4] informs this experiment. Repeated evidence [1] is noted.")
        document.add_paragraph("Figure 1(a): Experimental setup", style="Caption")
        document.add_paragraph("Figure 1(b): Control setup", style="Caption")
        document.add_picture(io.BytesIO(PNG))
        document.add_paragraph("TABLE II. Summary scores", style="Caption")
        table = document.add_table(rows=2, cols=2)
        table.cell(0, 0).text, table.cell(0, 1).text = "Model", "Score"
        table.cell(1, 0).text, table.cell(1, 1).text = "A", "0.93"
        document.add_heading("References", 1)
        for number, name in ((1, "Alpha"), (3, "Gamma"), (4, "Delta")):
            document.add_paragraph(f'[{number}] H. Author, "{name}", 2020. doi:10.1000/docx.{number}')
    else:
        document.add_paragraph("Synthetic DOCX Journal Manuscript", style="Title")
        document.add_heading("Background", 1)
        document.add_paragraph("The model follows (Smith, 2020) and (Ray, 2021). Figure 2 summarizes it.")
        document.add_paragraph("Fig. 2: Workflow overview", style="Caption")
        document.add_picture(io.BytesIO(PNG))
        document.add_paragraph("Table 1: Borderless evaluation", style="Caption")
        table = document.add_table(rows=2, cols=2)
        table.cell(0, 0).text, table.cell(0, 1).text = "Model", "Score"
        table.cell(1, 0).text, table.cell(1, 1).text = "B", "0.94"
        document.add_heading("References", 1)
        document.add_paragraph("Smith, A. (2020). Workflow study. doi:10.1000/docx.j1")
        document.add_paragraph("Ray, B. (2021). Evaluation study. doi:10.1000/docx.j2")
    output = io.BytesIO()
    document.save(output)
    return output.getvalue()


def make_case(case_id: str) -> tuple[bytes, str]:
    if case_id in PDF_CASES:
        return _pdf(PDF_CASES[case_id]), "pdf"
    if case_id in {"docx_ieee", "docx_journal"}:
        return _docx(case_id), "docx"
    raise KeyError(case_id)
