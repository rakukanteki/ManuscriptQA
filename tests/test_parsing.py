"""Ground-truth synthetic document parsing and source-anchor tests."""

import base64
import hashlib
import io
import uuid
import zipfile

import pytest
from docx import Document
from docx.oxml import OxmlElement
from manuproof.parsing.anchors import anchor_for
from manuproof.parsing.orchestrator import extract_document
from pypdf import PdfReader, PdfWriter
from reportlab.pdfgen import canvas


def _parse(tmp_path, data: bytes, file_format: str):
    source = tmp_path / f"synthetic.{file_format}"
    source.write_bytes(data)
    return extract_document(source, file_format, str(uuid.uuid4()), str(uuid.uuid4()), hashlib.sha256(data).hexdigest())


def two_column_pdf() -> bytes:
    output = io.BytesIO()
    pdf = canvas.Canvas(output, pagesize=(612, 792))
    pdf.setFont("Helvetica-Bold", 16)
    pdf.drawString(70, 745, "Synthetic Two Column Study")
    pdf.setFont("Helvetica-Bold", 11)
    pdf.drawString(55, 675, "1 INTRODUCTION")
    pdf.setFont("Helvetica", 10)
    for index in range(8):
        left = f"LEFT {index + 1} evaluates a synthetic sample"
        if index == 2:
            left += " [1, 3-4] (Smith, 2020)"
        pdf.drawString(55, 650 - index * 16, left)
        pdf.drawString(325, 650 - index * 16, f"RIGHT {index + 1} reports a separate result")
    pdf.setFont("Helvetica-Bold", 11)
    pdf.drawString(325, 492, "REFERENCES")
    pdf.setFont("Helvetica", 9)
    pdf.drawString(325, 475, '[1] A. Smith, "Synthetic Study", 2020.')
    pdf.drawString(325, 460, "doi:10.1234/synthetic.2020")
    pdf.showPage()
    pdf.save()
    return output.getvalue()


def structured_docx() -> bytes:
    document = Document()
    document.add_paragraph("Synthetic DOCX Study", style="Title")
    document.add_heading("Abstract", 1)
    paragraph = document.add_paragraph()
    paragraph.add_run("A formatted ").bold = True
    paragraph.add_run("result [1] (Smith, 2020).")
    document.add_heading("Methods", 1)
    table = document.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "Metric"
    table.cell(0, 1).text = "0.95"
    paragraph = document.add_paragraph("Equation: ")
    math = OxmlElement("m:oMath")
    run = OxmlElement("m:r")
    token = OxmlElement("m:t")
    token.text = "x=1"
    run.append(token)
    math.append(run)
    paragraph._p.append(math)
    tiny_png = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9Y9VlX8AAAAASUVORK5CYII=")
    document.add_picture(io.BytesIO(tiny_png))
    document.add_heading("References", 1)
    document.add_paragraph('[1] A. Smith, "Synthetic Study", 2020. doi:10.1234/synthetic.2020')
    stream = io.BytesIO()
    document.save(stream)
    return stream.getvalue()


def test_pdf_two_column_order_citations_and_boxes(tmp_path):
    document = _parse(tmp_path, two_column_pdf(), "pdf")
    text = "\n".join(block.original_text for block in document.blocks)
    assert document.pages[0].detected_columns == 2
    assert text.index("LEFT 1") < text.index("LEFT 8") < text.index("RIGHT 1") < text.index("RIGHT 8")
    assert {section.kind for section in document.sections} >= {"introduction", "references"}
    assert {citation.style for citation in document.citations} == {"numeric", "author_year"}
    numeric = next(citation for citation in document.citations if citation.style == "numeric")
    assert numeric.reference_numbers == [1, 3, 4]
    assert numeric.anchor.boxes and numeric.anchor.line_ids
    assert document.bibliography[0].number == 1
    assert document.bibliography[0].doi == "10.1234/synthetic.2020"


def test_docx_styles_runs_table_equation_image_and_reference(tmp_path):
    document = _parse(tmp_path, structured_docx(), "docx")
    assert document.pages == []
    assert {section.kind for section in document.sections} >= {"abstract", "methodology", "references"}
    assert any(block.kind == "title" for block in document.blocks)
    assert any(block.kind == "table_cell" and "/r1/c2/" in block.source_path for block in document.blocks)
    assert any(span.bold for block in document.blocks for span in block.spans)
    assert document.equations and document.equations[0].kind == "omml_equation"
    assert document.images and document.images[0].metadata["size_bytes"] > 0
    assert document.bibliography[0].doi == "10.1234/synthetic.2020"
    assert len(document.citations) == 2
    assert all(citation.anchor.page_index is None and not citation.anchor.boxes for citation in document.citations)
    block = next(block for block in document.blocks if "result [1]" in block.original_text)
    anchor = anchor_for(block, block.original_text.index("[1]"), block.original_text.index("[1]") + 3)
    assert anchor.quote == "[1]" and anchor.source_path and anchor.run_indexes


def test_rotated_pdf_coordinate_metadata(tmp_path):
    reader = PdfReader(io.BytesIO(two_column_pdf()))
    writer = PdfWriter()
    writer.add_page(reader.pages[0]).rotate(90)
    stream = io.BytesIO()
    writer.write(stream)
    document = _parse(tmp_path, stream.getvalue(), "pdf")
    assert document.pages[0].rotation == 90
    assert document.pages[0].width == pytest.approx(792, abs=1)
    assert document.pages[0].height == pytest.approx(612, abs=1)


def test_image_only_pdf_requires_ocr(tmp_path):
    output = io.BytesIO()
    pdf = canvas.Canvas(output)
    pdf.rect(40, 40, 200, 100)
    pdf.showPage()
    pdf.save()
    document = _parse(tmp_path, output.getvalue(), "pdf")
    assert document.quality.requires_ocr is True
    assert document.quality.pages_without_text == 1
    assert any(warning.code == "ocr_required" for warning in document.warnings)


def test_checksum_mismatch_rejected(tmp_path):
    source = tmp_path / "sample.pdf"
    source.write_bytes(two_column_pdf())
    with pytest.raises(ValueError, match="checksum"):
        extract_document(source, "pdf", str(uuid.uuid4()), str(uuid.uuid4()), "0" * 64)


def test_single_column_pdf_caption_and_page_number(tmp_path):
    output = io.BytesIO()
    pdf = canvas.Canvas(output, pagesize=(612, 792))
    pdf.setFont("Helvetica-Bold", 16)
    pdf.drawString(70, 735, "Single Column Sample")
    pdf.setFont("Helvetica", 10)
    pdf.drawString(70, 680, "This paragraph stays in one reading column.")
    pdf.drawString(70, 645, "Figure 1. Synthetic apparatus")
    pdf.drawString(70, 610, "Table 1. Synthetic measurements")
    pdf.drawString(300, 25, "1")
    pdf.save()
    document = _parse(tmp_path, output.getvalue(), "pdf")
    assert document.pages[0].detected_columns == 1
    assert len(document.figures) == 1
    assert len(document.tables) == 1
    assert any(block.kind == "page_number" for block in document.blocks)


def test_corrupt_docx_fails_explicitly(tmp_path):
    with pytest.raises(zipfile.BadZipFile):
        _parse(tmp_path, b"not a zip archive", "docx")


def test_docx_unsupported_content_control_reports_warning(tmp_path):
    document = Document()
    control = OxmlElement("w:sdt")
    content = OxmlElement("w:sdtContent")
    paragraph = OxmlElement("w:p")
    run = OxmlElement("w:r")
    text = OxmlElement("w:t")
    text.text = "Controlled text"
    run.append(text)
    paragraph.append(run)
    content.append(paragraph)
    control.append(content)
    document._element.body.append(control)
    stream = io.BytesIO()
    document.save(stream)
    parsed = _parse(tmp_path, stream.getvalue(), "docx")
    assert any(warning.code == "unsupported_body_element" for warning in parsed.warnings)


def test_anchor_is_deterministic_for_same_version_and_bytes(tmp_path):
    data = two_column_pdf()
    source = tmp_path / "repeat.pdf"
    source.write_bytes(data)
    manuscript_id = str(uuid.uuid4())
    version_id = str(uuid.uuid4())
    checksum = hashlib.sha256(data).hexdigest()
    first = extract_document(source, "pdf", manuscript_id, version_id, checksum)
    second = extract_document(source, "pdf", manuscript_id, version_id, checksum)
    assert [citation.anchor.model_dump() for citation in first.citations] == [citation.anchor.model_dump() for citation in second.citations]
