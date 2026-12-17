from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

try:
    import fitz  # type: ignore
except ImportError:  # pragma: no cover
    fitz = None

from extract_pdf_assets import (
    _classify_visual_quality,
    _count_paragraph_text_chars_in_bbox,
    _estimate_figure_bbox_above_caption,
    _grow_table_region,
    _looks_like_text_table_row,
    _other_caption_labels_for_crop,
    _restrict_row_to_caption_column,
    _row_is_table_like,
    _unique_figure_asset_filename,
    extract_figure_regions,
)
from pdf_captions import (
    CAPTION_RE,
    caption_match_is_inline_reference,
    classify_caption_kind,
    find_caption_blocks,
)


PROJECT_ROOT = Path(__file__).resolve().parents[1]
EXTRACT_PDF_ASSETS_SCRIPT = PROJECT_ROOT / "skills" / "deeppapernote" / "scripts" / "extract_pdf_assets.py"


def write_test_pdf(path: Path, pages: list[str]) -> None:
    if fitz is None:
        pytest.skip("PyMuPDF is required for PDF asset integration tests.")
    doc = fitz.open()
    try:
        for text in pages:
            page = doc.new_page()
            page.insert_text((72, 72), text)
        doc.save(path)
    finally:
        doc.close()


def write_fetch_input(path: Path, pdf_path: Path, *, title: str) -> None:
    path.write_text(
        json.dumps(
            {
                "status": "ok",
                "script": "fetch_pdf.py",
                "paper_id": "paper:test",
                "title": title,
                "pdf_path": str(pdf_path),
                "identity_contract": {
                    "artifact_type": "canonical_identity",
                    "schema_version": 2,
                    "paper_id": "paper:test",
                    "identity_verdict": "accepted",
                    "work_level_identity": {"title": title},
                },
            }
        ),
        encoding="utf-8",
    )


def write_captioned_figure_pdf(path: Path) -> None:
    if fitz is None:
        pytest.skip("PyMuPDF is required for PDF asset integration tests.")
    doc = fitz.open()
    try:
        page = doc.new_page(width=600.0, height=800.0)
        page.draw_rect(fitz.Rect(80.0, 80.0, 520.0, 300.0), width=2.0)
        page.draw_line(fitz.Point(90.0, 280.0), fitz.Point(500.0, 100.0), width=2.0)
        page.insert_text((88.0, 98.0), "panel A", fontsize=10)
        page.insert_text((45.0, 190.0), "axis title", fontsize=10)
        page.insert_text((466.0, 292.0), "edge label", fontsize=10)
        page.insert_text(
            (80.0, 340.0),
            "Figure 1. Architecture overview with a long external caption.",
            fontsize=10,
        )
        page.insert_text(
            (80.0, 372.0),
            "Surrounding paper prose must not become image pixels.",
            fontsize=10,
        )
        doc.save(path)
    finally:
        doc.close()


def write_figure_with_multiline_bottom_label(path: Path) -> None:
    if fitz is None:
        pytest.skip("PyMuPDF is required for PDF asset integration tests.")
    doc = fitz.open()
    try:
        page = doc.new_page(width=600.0, height=800.0)
        page.draw_rect(fitz.Rect(80.0, 80.0, 520.0, 300.0), width=2.0)
        page.insert_text((88.0, 318.0), "(a) bottom panel", fontsize=10)
        page.insert_text((88.0, 336.0), "continued label, d = 2000", fontsize=10)
        page.insert_text(
            (80.0, 380.0),
            "Figure 1: Synthetic figure with a multi-line bottom label.",
            fontsize=10,
        )
        doc.save(path)
    finally:
        doc.close()


def write_tables_with_captions_above_and_below(path: Path) -> None:
    if fitz is None:
        pytest.skip("PyMuPDF is required for PDF asset integration tests.")
    doc = fitz.open()
    try:
        for caption_above in (True, False):
            page = doc.new_page(width=600.0, height=800.0)
            caption_y = 80.0 if caption_above else 230.0
            table_top = 110.0 if caption_above else 70.0
            page.insert_text(
                (80.0, caption_y),
                (
                    f"Table {1 if caption_above else 2}. Main benchmark results across "
                    "methods, scores, compute costs, and all evaluation settings."
                ),
                fontsize=10,
            )
            rows = [
                ("Method", "Score", "Cost"),
                ("Alpha", "91.2", "8.0"),
                ("Beta", "89.4", "5.5"),
                ("Gamma", "87.1", "4.2"),
            ]
            for row_index, row in enumerate(rows):
                baseline = table_top + row_index * 24.0
                for column_index, value in enumerate(row):
                    page.insert_text(
                        (90.0 + column_index * 150.0, baseline),
                        value,
                        fontsize=10,
                    )
            page.draw_rect(
                fitz.Rect(80.0, table_top - 14.0, 500.0, table_top + 80.0),
                width=1.0,
            )
        doc.save(path)
    finally:
        doc.close()


def test_extract_pdf_assets_emits_asset_coverage(tmp_path: Path) -> None:
    pdf_path = tmp_path / "paper.pdf"
    write_test_pdf(pdf_path, ["Page 1", "Page 2", "Page 3"])
    input_path = tmp_path / "input.json"
    output_path = tmp_path / "assets.json"
    write_fetch_input(input_path, pdf_path, title="Coverage Paper")

    subprocess.run(
        [
            sys.executable,
            str(EXTRACT_PDF_ASSETS_SCRIPT),
            "--input",
            str(input_path),
            "--output",
            str(output_path),
            "--assets-dir",
            str(tmp_path / "assets"),
            "--max-pages",
            "2",
        ],
        check=True,
    )

    payload = json.loads(output_path.read_text(encoding="utf-8"))
    assert payload["asset_coverage"] == {
        "total_pages": 3,
        "asset_max_pages": 2,
        "asset_pages_scanned": 2,
        "truncated_due_to_asset_page_limit": True,
    }


def test_extract_pdf_assets_emits_caption_free_visual_body_and_page_preview(
    tmp_path: Path,
) -> None:
    pdf_path = tmp_path / "paper.pdf"
    write_captioned_figure_pdf(pdf_path)
    input_path = tmp_path / "input.json"
    output_path = tmp_path / "assets.json"
    write_fetch_input(input_path, pdf_path, title="Caption Free Figure")

    subprocess.run(
        [
            sys.executable,
            str(EXTRACT_PDF_ASSETS_SCRIPT),
            "--input",
            str(input_path),
            "--output",
            str(output_path),
            "--assets-dir",
            str(tmp_path / "assets"),
            "--figure-dpi",
            "72",
        ],
        check=True,
    )

    payload = json.loads(output_path.read_text(encoding="utf-8"))
    asset = payload["figure_assets"][0]
    assert asset["label"] == "Figure 1"
    assert asset["bbox_pt"][0] <= 45.0
    assert asset["bbox_pt"][2] >= 520.0
    assert asset["bbox_pt"][3] < 329.0
    assert asset["caption_text"].startswith("Figure 1.")
    assert Path(asset["page_preview_path"]).is_file()


def test_extract_pdf_assets_keeps_multiline_bottom_label_above_caption(
    tmp_path: Path,
) -> None:
    pdf_path = tmp_path / "multiline-label.pdf"
    write_figure_with_multiline_bottom_label(pdf_path)
    input_path = tmp_path / "input.json"
    output_path = tmp_path / "assets.json"
    write_fetch_input(input_path, pdf_path, title="Multiline Bottom Label")

    subprocess.run(
        [
            sys.executable,
            str(EXTRACT_PDF_ASSETS_SCRIPT),
            "--input",
            str(input_path),
            "--output",
            str(output_path),
            "--assets-dir",
            str(tmp_path / "assets"),
            "--figure-dpi",
            "72",
        ],
        check=True,
    )

    payload = json.loads(output_path.read_text(encoding="utf-8"))
    asset = payload["figure_assets"][0]
    doc = fitz.open(pdf_path)
    try:
        second_label = doc[0].search_for("continued label, d = 2000")[0]
        caption = doc[0].search_for(
            "Figure 1: Synthetic figure with a multi-line bottom label."
        )[0]
    finally:
        doc.close()

    assert asset["bbox_pt"][3] >= second_label.y1
    assert asset["bbox_pt"][3] < caption.y0
    assert Path(asset["path"]).is_file()


def test_extract_pdf_assets_excludes_table_captions_above_and_below(
    tmp_path: Path,
) -> None:
    pdf_path = tmp_path / "tables.pdf"
    write_tables_with_captions_above_and_below(pdf_path)
    input_path = tmp_path / "input.json"
    output_path = tmp_path / "assets.json"
    write_fetch_input(input_path, pdf_path, title="Caption Free Tables")

    subprocess.run(
        [
            sys.executable,
            str(EXTRACT_PDF_ASSETS_SCRIPT),
            "--input",
            str(input_path),
            "--output",
            str(output_path),
            "--assets-dir",
            str(tmp_path / "assets"),
            "--figure-dpi",
            "72",
        ],
        check=True,
    )

    payload = json.loads(output_path.read_text(encoding="utf-8"))
    tables = {item["label"]: item for item in payload["figure_assets"]}
    assert set(tables) == {"Table 1", "Table 2"}

    doc = fitz.open(pdf_path)
    try:
        first_caption = find_caption_blocks(doc[0])[0]["bbox"]
        second_caption = find_caption_blocks(doc[1])[0]["bbox"]
    finally:
        doc.close()

    assert tables["Table 1"]["bbox_pt"][1] > first_caption[3]
    assert tables["Table 1"]["bbox_pt"][1] <= 100.0
    assert tables["Table 2"]["bbox_pt"][3] < second_caption[1]
    assert tables["Table 2"]["bbox_pt"][3] >= 150.0


def write_embedded_bitmap_pdf(path: Path) -> None:
    if fitz is None:
        pytest.skip("PyMuPDF is required for PDF asset integration tests.")
    doc = fitz.open()
    try:
        page = doc.new_page()
        page.insert_text((72, 72), "A page with three embedded bitmaps, two of them distinct.")
        red = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 8, 8), False)
        red.clear_with(200)
        blue = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 16, 16), False)
        blue.clear_with(60)
        reused = page.insert_image(fitz.Rect(72, 100, 172, 200), pixmap=red)
        page.insert_image(fitz.Rect(200, 100, 300, 200), pixmap=blue)
        page.insert_image(fitz.Rect(72, 220, 172, 320), xref=reused)
        doc.new_page().insert_text((72, 72), "A text-only page.")
        doc.save(path)
    finally:
        doc.close()


def payload_file_paths(value: object) -> list[str]:
    paths: list[str] = []
    if isinstance(value, dict):
        for key, item in value.items():
            if isinstance(item, str) and (key == "path" or key.endswith("_path")):
                paths.append(item)
            else:
                paths.extend(payload_file_paths(item))
    elif isinstance(value, list):
        for item in value:
            paths.extend(payload_file_paths(item))
    return paths


def test_extract_pdf_assets_counts_embedded_bitmaps_without_writing_them(
    tmp_path: Path,
) -> None:
    pdf_path = tmp_path / "paper.pdf"
    write_embedded_bitmap_pdf(pdf_path)
    input_path = tmp_path / "input.json"
    output_path = tmp_path / "assets.json"
    assets_dir = tmp_path / "assets"
    write_fetch_input(input_path, pdf_path, title="Embedded Bitmap Paper")

    subprocess.run(
        [
            sys.executable,
            str(EXTRACT_PDF_ASSETS_SCRIPT),
            "--input",
            str(input_path),
            "--output",
            str(output_path),
            "--assets-dir",
            str(assets_dir),
        ],
        check=True,
    )

    payload = json.loads(output_path.read_text(encoding="utf-8"))
    assert [page["image_count"] for page in payload["page_assets"]] == [2, 0]
    assert "image_assets" not in payload
    assert sorted(path.name for path in (assets_dir / "images").iterdir()) == []
    for recorded in payload_file_paths(payload):
        assert Path(recorded).exists(), recorded


def test_extract_pdf_assets_default_scans_short_pdf_without_truncation(tmp_path: Path) -> None:
    pdf_path = tmp_path / "paper.pdf"
    write_test_pdf(pdf_path, ["Page 1", "Page 2", "Page 3"])
    input_path = tmp_path / "input.json"
    output_path = tmp_path / "assets.json"
    write_fetch_input(input_path, pdf_path, title="Coverage Paper")

    subprocess.run(
        [
            sys.executable,
            str(EXTRACT_PDF_ASSETS_SCRIPT),
            "--input",
            str(input_path),
            "--output",
            str(output_path),
            "--assets-dir",
            str(tmp_path / "assets"),
        ],
        check=True,
    )

    payload = json.loads(output_path.read_text(encoding="utf-8"))
    assert payload["asset_coverage"] == {
        "total_pages": 3,
        "asset_max_pages": 40,
        "asset_pages_scanned": 3,
        "truncated_due_to_asset_page_limit": False,
    }


def test_extract_pdf_assets_default_truncates_after_40_pages(tmp_path: Path) -> None:
    pdf_path = tmp_path / "paper.pdf"
    write_test_pdf(pdf_path, [f"Page {index}" for index in range(1, 42)])
    input_path = tmp_path / "input.json"
    output_path = tmp_path / "assets.json"
    write_fetch_input(input_path, pdf_path, title="Long Coverage Paper")

    subprocess.run(
        [
            sys.executable,
            str(EXTRACT_PDF_ASSETS_SCRIPT),
            "--input",
            str(input_path),
            "--output",
            str(output_path),
            "--assets-dir",
            str(tmp_path / "assets"),
        ],
        check=True,
    )

    payload = json.loads(output_path.read_text(encoding="utf-8"))
    assert payload["asset_coverage"] == {
        "total_pages": 41,
        "asset_max_pages": 40,
        "asset_pages_scanned": 40,
        "truncated_due_to_asset_page_limit": True,
    }


def _ocr_ready() -> bool:
    if shutil.which("tesseract") is None:
        return False
    probe = subprocess.run([sys.executable, "-c", "import pytesseract"], env=_env_with_ocr())
    return probe.returncode == 0


def _env_with_ocr() -> dict[str, str]:
    """The test environment minus the shadow pytesseract that conftest installs."""
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(
        part for part in env.get("PYTHONPATH", "").split(os.pathsep)
        if part and Path(part).name != "no_ocr"
    )
    return env


@pytest.mark.skipif(not _ocr_ready(), reason="needs tesseract and pytesseract")
def test_a_page_without_searchable_text_is_ocred(tmp_path: Path) -> None:
    pdf_path = tmp_path / "paper.pdf"
    write_test_pdf(pdf_path, ["OCR CHECK"])
    input_path = tmp_path / "input.json"
    output_path = tmp_path / "assets.json"
    write_fetch_input(input_path, pdf_path, title="OCR Paper")
    subprocess.run(
        [sys.executable, str(EXTRACT_PDF_ASSETS_SCRIPT), "--input", str(input_path),
         "--output", str(output_path), "--assets-dir", str(tmp_path / "assets")],
        check=True, env=_env_with_ocr(),
    )
    payload = json.loads(output_path.read_text(encoding="utf-8"))
    assert payload["ocr_available"] is True
    page = payload["page_assets"][0]
    assert page["text_extraction_method"] == "ocr"
    assert "OCR" in page["page_text"]


def test_text_table_row_accepts_explicit_column_separators() -> None:
    assert _looks_like_text_table_row("Method | Strengths | Weaknesses") is True


def test_caption_re_supports_conservative_appendix_labels() -> None:
    assert CAPTION_RE.match("Fig. S1. Supplemental ablation.")
    assert CAPTION_RE.match("Figure A2: Appendix pipeline.")
    assert CAPTION_RE.match("Table S3 Extended results.")


def test_caption_re_supports_extended_scheme_algorithm_labels() -> None:
    assert CAPTION_RE.match("Extended Data Fig. 1. Extra examples.")
    assert CAPTION_RE.match("Extended Data Figure 1. Extra examples.")
    assert CAPTION_RE.match("Extended Data Table 1. Extra results.")
    assert CAPTION_RE.match("Scheme 2. Synthetic route.")
    assert CAPTION_RE.match("Algorithm 1 Training loop.")


def test_caption_re_rejects_caption_like_prose() -> None:
    assert CAPTION_RE.match("Figure out whether the method generalizes.") is None
    assert CAPTION_RE.match("Table stakes for evaluation are high.") is None
    assert CAPTION_RE.match("Figuratively speaking, this is not a caption.") is None


def test_caption_match_rejects_inline_table_reference() -> None:
    text = "Table 8 summarizes the results from this ablation study."
    match = CAPTION_RE.match(text)

    assert match is not None
    assert caption_match_is_inline_reference(text, match) is True


def test_caption_match_accepts_title_style_caption_without_separator() -> None:
    text = "Figure 1 Model overview"
    match = CAPTION_RE.match(text)

    assert match is not None
    assert caption_match_is_inline_reference(text, match) is False


def test_caption_match_accepts_punctuated_caption() -> None:
    text = "Table 8. Results from the ablation study."
    match = CAPTION_RE.match(text)

    assert match is not None
    assert caption_match_is_inline_reference(text, match) is False


def test_caption_re_keeps_ambiguous_forms_out() -> None:
    assert CAPTION_RE.match("Figure 2.1. Hierarchical result.") is None
    assert CAPTION_RE.match("Figure 3(a). Subpanel detail.") is None


def test_supported_table_captions_classify_as_table() -> None:
    assert classify_caption_kind("Supplementary Table 2") == "table"
    assert classify_caption_kind("Extended Data Table 1") == "table"
    assert classify_caption_kind("Supplementary Figure 1") == "figure"
    assert classify_caption_kind("Extended Data Fig. 1") == "figure"
    assert classify_caption_kind("Scheme 2") == "figure"
    assert classify_caption_kind("Algorithm 1") == "figure"


def test_text_table_row_accepts_compact_text_comparison_row() -> None:
    assert _looks_like_text_table_row("BERT strong baseline poor interpretability") is True


def test_text_table_row_rejects_natural_language_sentence() -> None:
    text = "This method improves robustness because it uses a better training objective."

    assert _looks_like_text_table_row(text) is False


def test_row_is_table_like_accepts_single_line_text_table_row() -> None:
    row = {"members": [{"text": "Method | Strengths | Weaknesses"}], "text": "Method | Strengths | Weaknesses"}

    assert _row_is_table_like(row) is True


def test_restrict_row_to_caption_column_removes_opposite_column_cells() -> None:
    if fitz is None:
        pytest.skip("PyMuPDF is required for page rect construction.")
    row = {
        "bbox": (70.0, 80.0, 550.0, 92.0),
        "members": [
            {"bbox": (70.0, 80.0, 210.0, 92.0), "text": "optimizer AdamW"},
            {"bbox": (330.0, 80.0, 410.0, 92.0), "text": "MAE"},
            {"bbox": (440.0, 80.0, 550.0, 92.0), "text": "ViT-H 76.6"},
        ],
        "text": "optimizer AdamW MAE ViT-H 76.6",
    }
    page_rect = fitz.Rect(0.0, 0.0, 600.0, 800.0)

    restricted = _restrict_row_to_caption_column(row, (320.0, 120.0, 560.0, 150.0), page_rect)

    assert restricted is not None
    assert restricted["text"] == "MAE ViT-H 76.6"
    assert restricted["bbox"] == (330.0, 80.0, 550.0, 92.0)


def test_restrict_row_to_caption_column_ignores_tiny_midline_overlap() -> None:
    if fitz is None:
        pytest.skip("PyMuPDF is required for page rect construction.")
    row = {
        "bbox": (50.0, 80.0, 530.0, 92.0),
        "members": [
            {"bbox": (50.0, 80.0, 286.0, 92.0), "text": "left-column prose barely touches band"},
            {"bbox": (330.0, 80.0, 410.0, 92.0), "text": "iNat 2017"},
            {"bbox": (440.0, 80.0, 530.0, 92.0), "text": "83.4 [55]"},
        ],
        "text": "left-column prose barely touches band iNat 2017 83.4 [55]",
    }
    page_rect = fitz.Rect(0.0, 0.0, 600.0, 800.0)

    restricted = _restrict_row_to_caption_column(row, (308.0, 120.0, 545.0, 150.0), page_rect)

    assert restricted is not None
    assert restricted["text"] == "iNat 2017 83.4 [55]"
    assert restricted["bbox"] == (330.0, 80.0, 530.0, 92.0)


def test_restrict_row_to_caption_column_skips_opposite_column_row() -> None:
    if fitz is None:
        pytest.skip("PyMuPDF is required for page rect construction.")
    row = {
        "bbox": (70.0, 80.0, 240.0, 92.0),
        "members": [
            {"bbox": (70.0, 80.0, 160.0, 92.0), "text": "optimizer"},
            {"bbox": (180.0, 80.0, 240.0, 92.0), "text": "AdamW"},
        ],
        "text": "optimizer AdamW",
    }
    page_rect = fitz.Rect(0.0, 0.0, 600.0, 800.0)

    restricted = _restrict_row_to_caption_column(row, (320.0, 120.0, 560.0, 150.0), page_rect)

    assert restricted is None


def test_restrict_row_to_caption_column_skips_near_mid_opposite_row() -> None:
    if fitz is None:
        pytest.skip("PyMuPDF is required for page rect construction.")
    row = {
        "bbox": (50.0, 80.0, 286.0, 92.0),
        "members": [
            {"bbox": (50.0, 80.0, 286.0, 92.0), "text": "left-column prose barely touches band"},
        ],
        "text": "left-column prose barely touches band",
    }
    page_rect = fitz.Rect(0.0, 0.0, 600.0, 800.0)

    restricted = _restrict_row_to_caption_column(row, (308.0, 120.0, 545.0, 150.0), page_rect)

    assert restricted is None


def test_figure_bbox_does_not_use_caption_width_to_rescue_narrow_visual() -> None:
    if fitz is None:
        pytest.skip("PyMuPDF is required for figure bbox tests.")
    doc = fitz.open()
    try:
        page = doc.new_page(width=600.0, height=800.0)
        page.draw_rect(fitz.Rect(115.0, 86.0, 175.0, 118.0))
        page.insert_text(
            (86.0, 154.0),
            "Figure 2. Residual learning: a building block.",
            fontsize=10,
        )
        page.insert_textbox(
            fitz.Rect(330.0, 80.0, 555.0, 220.0),
            "ImageNet test set results are described here in a nearby body paragraph.",
            fontsize=11,
        )
        anchor = [item for item in find_caption_blocks(page) if item["label"] == "Figure 2"][0]

        bbox = _estimate_figure_bbox_above_caption(page, anchor, None, page.rect)

        assert bbox is None
    finally:
        doc.close()


def test_figure_bbox_clamps_visual_rects_below_caption() -> None:
    if fitz is None:
        pytest.skip("PyMuPDF is required for figure bbox tests.")
    doc = fitz.open()
    try:
        page = doc.new_page(width=600.0, height=800.0)
        page.draw_rect(fitz.Rect(0.0, -40.0, 600.0, 250.0))
        page.insert_text(
            (86.0, 154.0),
            "Figure 3. Model comparison.",
            fontsize=10,
        )
        anchor = [item for item in find_caption_blocks(page) if item["label"] == "Figure 3"][0]

        bbox = _estimate_figure_bbox_above_caption(page, anchor, None, page.rect)

        assert bbox is not None
        assert bbox[3] < 190.0
    finally:
        doc.close()


SIDE_PROSE = " ".join(["The running text of the paper continues in this column."] * 12)


def add_side_figure(page, x0: float, x1: float) -> None:
    for top, bottom in ((50.0, 200.0), (216.0, 400.0), (416.0, 560.0)):
        page.draw_rect(fitz.Rect(x0, top, x1, bottom), fill=(0.2, 0.4, 0.8))
    page.insert_text((x0 + 60.0, 574.0), "Distance to TSS (bp)", fontsize=8)


def side_crop_bbox(page, tmp_path: Path, label: str) -> list[float] | None:
    assets = extract_figure_regions(page, 1, tmp_path, find_caption_blocks(page))
    return next((asset["bbox_pt"] for asset in assets if asset["label"] == label), None)


def test_side_caption_crops_the_figure_in_the_next_column(tmp_path: Path) -> None:
    if fitz is None:
        pytest.skip("PyMuPDF is required for figure bbox tests.")
    doc = fitz.open()
    try:
        page = doc.new_page(width=595.0, height=791.0)
        add_side_figure(page, 40.0, 296.0)
        page.insert_textbox(
            fitz.Rect(306.0, 48.0, 563.0, 200.0),
            "Fig. 1 | Position dependence. a, Frequency near starts. b, Motif profiles.",
            fontsize=9,
        )
        page.insert_textbox(fitz.Rect(40.0, 600.0, 296.0, 760.0), SIDE_PROSE, fontsize=9)
        bbox = side_crop_bbox(page, tmp_path, "Fig. 1")

        assert bbox is not None
        assert bbox[0] < 40.0 and 296.0 < bbox[2] < 306.0
        assert bbox[1] < 50.0
        assert 574.0 < bbox[3] < 600.0
    finally:
        doc.close()


def test_side_caption_crop_leaves_the_page_header_out(tmp_path: Path) -> None:
    if fitz is None:
        pytest.skip("PyMuPDF is required for figure bbox tests.")
    doc = fitz.open()
    try:
        page = doc.new_page(width=595.0, height=791.0)
        page.insert_text((40.0, 40.0), "Article", fontsize=12)
        add_side_figure(page, 40.0, 296.0)
        page.insert_textbox(
            fitz.Rect(306.0, 48.0, 563.0, 200.0),
            "Fig. 1 | Position dependence. a, Frequency near starts. b, Motif profiles.",
            fontsize=9,
        )

        bbox = side_crop_bbox(page, tmp_path, "Fig. 1")

        assert bbox is not None
        assert bbox[1] > 42.0
    finally:
        doc.close()


def test_side_caption_finds_a_figure_on_its_right(tmp_path: Path) -> None:
    if fitz is None:
        pytest.skip("PyMuPDF is required for figure bbox tests.")
    doc = fitz.open()
    try:
        page = doc.new_page(width=595.0, height=791.0)
        add_side_figure(page, 306.0, 563.0)
        page.insert_textbox(
            fitz.Rect(40.0, 48.0, 296.0, 200.0),
            "Fig. 2 | Natural variation. a, Variant effects. b, Classes of factors.",
            fontsize=9,
        )
        bbox = side_crop_bbox(page, tmp_path, "Fig. 2")

        assert bbox is not None
        assert bbox[0] > 296.0
    finally:
        doc.close()


def test_side_caption_ignores_a_figure_with_its_own_caption(tmp_path: Path) -> None:
    if fitz is None:
        pytest.skip("PyMuPDF is required for figure bbox tests.")
    doc = fitz.open()
    try:
        page = doc.new_page(width=595.0, height=791.0)
        page.draw_rect(fitz.Rect(40.0, 50.0, 296.0, 300.0), fill=(0.2, 0.4, 0.8))
        page.insert_textbox(
            fitz.Rect(40.0, 310.0, 296.0, 350.0), "Fig. 1 | The left figure.", fontsize=9
        )
        page.insert_textbox(
            fitz.Rect(306.0, 48.0, 563.0, 90.0), "Fig. 2 | A caption above its figure.", fontsize=9
        )

        assert side_crop_bbox(page, tmp_path, "Fig. 2") is None
    finally:
        doc.close()


def test_side_caption_leaves_a_figure_above_its_caption_alone(tmp_path: Path) -> None:
    if fitz is None:
        pytest.skip("PyMuPDF is required for figure bbox tests.")
    doc = fitz.open()
    try:
        page = doc.new_page(width=595.0, height=791.0)
        page.draw_rect(fitz.Rect(306.0, 50.0, 563.0, 200.0), fill=(0.2, 0.4, 0.8))
        page.draw_rect(fitz.Rect(40.0, 150.0, 296.0, 400.0), fill=(0.8, 0.4, 0.2))
        page.insert_textbox(
            fitz.Rect(306.0, 210.0, 563.0, 260.0), "Fig. 1 | A figure above.", fontsize=9
        )

        bbox = side_crop_bbox(page, tmp_path, "Fig. 1")

        assert bbox is not None
        assert bbox[0] > 296.0
        assert bbox[3] < 210.0
    finally:
        doc.close()


def test_side_caption_asset_passes_the_visual_quality_gate(tmp_path: Path) -> None:
    if fitz is None:
        pytest.skip("PyMuPDF is required for figure bbox tests.")
    doc = fitz.open()
    try:
        page = doc.new_page(width=595.0, height=791.0)
        add_side_figure(page, 40.0, 296.0)
        page.insert_textbox(
            fitz.Rect(306.0, 48.0, 563.0, 200.0),
            "Fig. 1 | Position dependence. a, Frequency near starts. b, Motif profiles.",
            fontsize=9,
        )
        page.insert_textbox(fitz.Rect(40.0, 600.0, 296.0, 760.0), SIDE_PROSE, fontsize=9)

        assets = extract_figure_regions(page, 1, tmp_path, find_caption_blocks(page))

        assert [asset["label"] for asset in assets] == ["Fig. 1"]
        assert assets[0]["quality_signals"]["visual_quality_status"] == "usable"
        assert assets[0]["bbox_pt"][2] < 306.0
    finally:
        doc.close()


def add_bitmap(page, rect: tuple[float, float, float, float]) -> None:
    pixmap = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 200, 300), False)
    pixmap.set_rect(pixmap.irect, (40, 120, 200))
    page.insert_image(fitz.Rect(*rect), pixmap=pixmap, keep_proportion=False)


def caption_above_figure_page(doc):
    """Lay out a journal page with a running header, then a caption, then its figure."""
    page = doc.new_page(width=595.0, height=842.0)
    page.insert_text((42.0, 50.0), "JOURNAL OF MENTAL HEALTH", fontsize=10)
    page.insert_text((400.0, 50.0), "Author et al", fontsize=10)
    page.insert_text(
        (42.0, 76.0),
        "Figure 1. Consolidated Standards of Reporting Trials flow diagram.",
        fontsize=8.5,
    )
    add_bitmap(page, (75.0, 85.0, 520.0, 770.0))
    return page


def test_caption_above_its_figure_crops_the_figure_below(tmp_path: Path) -> None:
    if fitz is None:
        pytest.skip("PyMuPDF is required for figure bbox tests.")
    doc = fitz.open()
    try:
        page = caption_above_figure_page(doc)

        assets = extract_figure_regions(page, 1, tmp_path, find_caption_blocks(page))

        assert [asset["label"] for asset in assets] == ["Figure 1"]
        x0, y0, x1, y1 = assets[0]["bbox_pt"]
        assert x0 <= 75.0 and x1 >= 520.0
        assert 76.0 < y0 <= 85.0 and y1 >= 770.0
        assert assets[0]["quality_signals"]["visual_quality_status"] == "usable"
    finally:
        doc.close()


def test_caption_with_no_visual_above_leaves_the_next_captioned_figure_alone(
    tmp_path: Path,
) -> None:
    if fitz is None:
        pytest.skip("PyMuPDF is required for figure bbox tests.")
    doc = fitz.open()
    try:
        page = doc.new_page(width=595.0, height=842.0)
        page.insert_textbox(fitz.Rect(72.0, 60.0, 523.0, 200.0), SIDE_PROSE, fontsize=9)
        page.insert_text((72.0, 230.0), "Figure 1. A diagram drawn as text.", fontsize=9)
        add_bitmap(page, (150.0, 240.0, 450.0, 500.0))
        page.insert_text((72.0, 515.0), "Figure 2. The figure above this caption.", fontsize=9)

        assets = extract_figure_regions(page, 1, tmp_path, find_caption_blocks(page))
        crops = {asset["label"]: asset["bbox_pt"] for asset in assets}

        assert crops["Figure 2"][1] < 240.0 and crops["Figure 2"][3] < 515.0
        assert "Figure 1" not in crops or crops["Figure 1"][3] < 240.0
    finally:
        doc.close()


def add_table_rows(page, top: float, name: str, rows: int = 6) -> None:
    for row in range(rows):
        y = top + row * 12.0
        page.insert_text((60.0, y), f"{name}{row}", fontsize=8)
        for column, x in enumerate((180.0, 280.0, 380.0, 480.0)):
            page.insert_text((x, y), f"{row}.{column}", fontsize=8)


def wide_table_caption(number: int) -> str:
    return (
        f"Table {number}. Absolute error across every scene in the benchmark, "
        "reported for each method and each training run."
    )


def table_crop_text(page, tmp_path: Path) -> dict[str, str]:
    assets = extract_figure_regions(page, 1, tmp_path, find_caption_blocks(page))
    return {
        asset["label"]: page.get_text(clip=fitz.Rect(asset["bbox_pt"])) for asset in assets
    }


def test_adjacent_tables_keep_their_own_body_above_the_caption(tmp_path: Path) -> None:
    if fitz is None:
        pytest.skip("PyMuPDF is required for table bbox tests.")
    doc = fitz.open()
    try:
        page = doc.new_page(width=600.0, height=800.0)
        add_table_rows(page, 80.0, "First")
        page.insert_text((60.0, 165.0), wide_table_caption(1), fontsize=9)
        add_table_rows(page, 190.0, "Second")
        page.insert_text((60.0, 275.0), wide_table_caption(2), fontsize=9)

        crops = table_crop_text(page, tmp_path)

        assert "First0" in crops["Table 1"] and "Second0" not in crops["Table 1"]
        assert "Second0" in crops["Table 2"] and "First0" not in crops["Table 2"]
    finally:
        doc.close()


def test_adjacent_tables_keep_their_own_body_below_the_caption(tmp_path: Path) -> None:
    if fitz is None:
        pytest.skip("PyMuPDF is required for table bbox tests.")
    doc = fitz.open()
    try:
        page = doc.new_page(width=600.0, height=800.0)
        page.insert_text((60.0, 80.0), wide_table_caption(1), fontsize=9)
        add_table_rows(page, 100.0, "First")
        page.insert_text((60.0, 190.0), wide_table_caption(2), fontsize=9)
        add_table_rows(page, 210.0, "Second")

        crops = table_crop_text(page, tmp_path)

        assert "First0" in crops["Table 1"] and "Second0" not in crops["Table 1"]
        assert "Second0" in crops["Table 2"] and "First0" not in crops["Table 2"]
    finally:
        doc.close()


def test_short_table_gets_its_own_crop(tmp_path: Path) -> None:
    if fitz is None:
        pytest.skip("PyMuPDF is required for table bbox tests.")
    doc = fitz.open()
    try:
        page = doc.new_page(width=600.0, height=800.0)
        page.insert_text((60.0, 200.0), wide_table_caption(1), fontsize=9)
        add_table_rows(page, 220.0, "Short", rows=3)

        crops = table_crop_text(page, tmp_path)

        assert "Short2" in crops["Table 1"]
    finally:
        doc.close()


COMPLEXITY_TABLE_ROWS = (
    ("Layer Type", "Complexity per Layer", "Sequential", "Maximum Path Length"),
    ("", "", "Operations", ""),
    ("Self-Attention", "O(n^2 · d)", "O(1)", "O(1)"),
    ("Recurrent", "O(n · d^2)", "O(n)", "O(n)"),
    ("Convolutional", "O(k · n · d^2)", "O(1)", "O(log_k(n))"),
    ("Self-Attention (restricted)", "O(r · n · d)", "O(1)", "O(n/r)"),
)


@pytest.mark.parametrize("caption_below", [False, True], ids=["caption-above", "caption-below"])
def test_table_crop_keeps_rows_around_a_wrapped_header_cell(
    tmp_path: Path, caption_below: bool
) -> None:
    """A table set as one text block of short cells is not prose to stop at."""
    if fitz is None:
        pytest.skip("PyMuPDF is required for table bbox tests.")
    doc = fitz.open()
    try:
        page = doc.new_page(width=600.0, height=800.0)
        writer = fitz.TextWriter(page.rect)
        font = fitz.Font("helv")
        caption = "Table 1: Per-layer complexity and path length for different layer types."
        top = 100.0
        if not caption_below:
            writer.append((60.0, top), caption, font=font, fontsize=9)
            top += 24.0
        for row, cells in enumerate(COMPLEXITY_TABLE_ROWS):
            for column, cell in enumerate(cells):
                if cell:
                    origin = (70.0 + column * 120.0, top + row * 11.0)
                    writer.append(origin, cell, font=font, fontsize=8)
        if caption_below:
            origin = (60.0, top + len(COMPLEXITY_TABLE_ROWS) * 11.0 + 14.0)
            writer.append(origin, caption, font=font, fontsize=9)
        writer.write_text(page)

        crops = table_crop_text(page, tmp_path)

        assert "Table 1" in crops
        assert "Layer Type" in crops["Table 1"]
        assert "O(n/r)" in crops["Table 1"]
    finally:
        doc.close()


def test_table_crop_stops_at_a_running_header_repeated_on_the_next_page(
    tmp_path: Path,
) -> None:
    if fitz is None:
        pytest.skip("PyMuPDF is required for table bbox tests.")
    header = "Scaling Synthetic Tables for High-Resolution Crops"
    doc = fitz.open()
    try:
        for _ in range(2):
            doc.new_page(width=612.0, height=792.0).insert_text((180.0, 52.0), header, fontsize=9)
        page = doc[0]
        columns = (420.0, 470.0, 520.0)
        page.insert_text((330.0, 76.0), "Model", fontsize=7)
        for column, x in enumerate(columns):
            page.insert_text((x, 76.0), f"Col{column}", fontsize=7)
        for row in range(10):
            y = 86.0 + row * 8.0
            page.insert_text((330.0, y), f"Method{row}", fontsize=7)
            for column, x in enumerate(columns):
                page.insert_text((x, y), f"0.{row}{column}", fontsize=7)
        page.insert_text((320.0, 180.0), "Table 5. Comparisons on a benchmark.", fontsize=8)

        crops = table_crop_text(page, tmp_path)

        assert "Model" in crops["Table 5"] and "Method9" in crops["Table 5"]
        assert "Scaling Synthetic" not in crops["Table 5"]
    finally:
        doc.close()


def paragraph_chars_in(page) -> int:
    return _count_paragraph_text_chars_in_bbox(page, tuple(page.rect), (0.0, 0.0, 0.0, 0.0))


def add_page_image(page, rect: tuple[float, float, float, float]) -> None:
    pixmap = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 40, 40), False)
    pixmap.set_rect(pixmap.irect, (240, 240, 240))
    page.insert_image(fitz.Rect(rect), pixmap=pixmap)


def test_table_cells_with_mixed_symbols_are_not_paragraph_text() -> None:
    if fitz is None:
        pytest.skip("PyMuPDF is required for text block tests.")
    doc = fitz.open()
    try:
        page = doc.new_page(width=600.0, height=800.0)
        cells = "\n".join(
            f"DUSt3R 224 {row}/1.76 6/2.02 3/1.75 5/1.54 9/2.35 (8.1) 26.9 × ✓"
            for row in range(5)
        )
        page.insert_textbox(fitz.Rect(40.0, 100.0, 560.0, 200.0), cells, fontsize=9)

        assert paragraph_chars_in(page) == 0
    finally:
        doc.close()


def test_prose_still_counts_as_paragraph_text() -> None:
    if fitz is None:
        pytest.skip("PyMuPDF is required for text block tests.")
    doc = fitz.open()
    try:
        page = doc.new_page(width=600.0, height=800.0)
        page.insert_textbox(fitz.Rect(40.0, 100.0, 300.0, 300.0), SIDE_PROSE, fontsize=9)

        assert paragraph_chars_in(page) > 200
    finally:
        doc.close()


def test_text_inside_an_embedded_image_is_not_paragraph_text() -> None:
    if fitz is None:
        pytest.skip("PyMuPDF is required for text block tests.")
    doc = fitz.open()
    try:
        page = doc.new_page(width=600.0, height=800.0)
        add_page_image(page, (60.0, 100.0, 540.0, 400.0))
        page.insert_textbox(fitz.Rect(80.0, 120.0, 520.0, 380.0), SIDE_PROSE, fontsize=9)

        assert paragraph_chars_in(page) == 0
    finally:
        doc.close()


def test_scanned_page_text_still_counts_as_paragraph_text() -> None:
    if fitz is None:
        pytest.skip("PyMuPDF is required for text block tests.")
    doc = fitz.open()
    try:
        page = doc.new_page(width=600.0, height=800.0)
        add_page_image(page, (0.0, 0.0, 600.0, 800.0))
        page.insert_textbox(fitz.Rect(80.0, 120.0, 520.0, 380.0), SIDE_PROSE, fontsize=9)

        assert paragraph_chars_in(page) > 200
    finally:
        doc.close()


def test_figure_crop_leaves_the_end_of_a_paragraph_out(tmp_path: Path) -> None:
    if fitz is None:
        pytest.skip("PyMuPDF is required for figure bbox tests.")
    doc = fitz.open()
    try:
        page = doc.new_page(width=600.0, height=800.0)
        sentence = "The running text of the paper continues in this column of the page."
        page.insert_textbox(
            fitz.Rect(60.0, 100.0, 540.0, 180.0),
            "\n".join([sentence] * 4 + ["This paragraph ends here."]),
            fontsize=9,
        )
        page.draw_rect(fitz.Rect(100.0, 172.0, 500.0, 400.0), fill=(0.2, 0.4, 0.8))
        page.insert_text((100.0, 416.0), "Figure 1. A figure below a paragraph.", fontsize=9)

        assets = extract_figure_regions(page, 1, tmp_path, find_caption_blocks(page))

        assert "ends here" not in page.get_text(clip=fitz.Rect(assets[0]["bbox_pt"]))
    finally:
        doc.close()


def test_short_wide_figure_gets_a_crop(tmp_path: Path) -> None:
    if fitz is None:
        pytest.skip("PyMuPDF is required for figure bbox tests.")
    doc = fitz.open()
    try:
        page = doc.new_page(width=600.0, height=800.0)
        page.draw_rect(fitz.Rect(100.0, 200.0, 500.0, 248.0), fill=(0.2, 0.4, 0.8))
        page.insert_text((100.0, 264.0), "Figure 1. A wide and short pipeline.", fontsize=9)

        assets = extract_figure_regions(page, 1, tmp_path, find_caption_blocks(page))

        assert [asset["label"] for asset in assets] == ["Figure 1"]
    finally:
        doc.close()


COLUMN_PROSE = "The running text of the paper continues in this column of the page. " * 7


def crop_boxes(page, tmp_path: Path) -> dict[str, list[float]]:
    assets = extract_figure_regions(page, 1, tmp_path, find_caption_blocks(page))
    return {asset["label"]: asset["bbox_pt"] for asset in assets}


def test_figure_crop_stays_out_of_an_occupied_column(tmp_path: Path) -> None:
    if fitz is None:
        pytest.skip("PyMuPDF is required for figure bbox tests.")
    doc = fitz.open()
    try:
        page = doc.new_page(width=612.0, height=792.0)
        page.draw_rect(fitz.Rect(60.0, 100.0, 290.0, 300.0), fill=(0.2, 0.4, 0.8))
        page.draw_rect(fitz.Rect(330.0, 120.0, 380.0, 170.0), fill=(0.8, 0.4, 0.2))
        page.insert_textbox(fitz.Rect(320.0, 180.0, 560.0, 330.0), COLUMN_PROSE, fontsize=9)
        page.insert_text((60.0, 320.0), "Figure 1. A figure in the left column.", fontsize=9)

        bbox = crop_boxes(page, tmp_path)["Figure 1"]

        assert bbox[2] < 310.0
    finally:
        doc.close()


def test_column_width_caption_keeps_a_full_width_figure(tmp_path: Path) -> None:
    if fitz is None:
        pytest.skip("PyMuPDF is required for figure bbox tests.")
    doc = fitz.open()
    try:
        page = doc.new_page(width=612.0, height=792.0)
        page.draw_rect(fitz.Rect(60.0, 100.0, 290.0, 300.0), fill=(0.2, 0.4, 0.8))
        page.draw_rect(fitz.Rect(320.0, 100.0, 560.0, 300.0), fill=(0.8, 0.4, 0.2))
        page.insert_text((60.0, 320.0), "Figure 1. A figure across the page.", fontsize=9)

        bbox = crop_boxes(page, tmp_path)["Figure 1"]

        assert bbox[2] > 555.0
    finally:
        doc.close()


def test_caption_in_the_other_column_does_not_cut_a_figure(tmp_path: Path) -> None:
    if fitz is None:
        pytest.skip("PyMuPDF is required for figure bbox tests.")
    doc = fitz.open()
    try:
        page = doc.new_page(width=612.0, height=792.0)
        page.draw_rect(fitz.Rect(60.0, 100.0, 290.0, 400.0), fill=(0.2, 0.4, 0.8))
        page.draw_rect(fitz.Rect(320.0, 100.0, 560.0, 200.0), fill=(0.8, 0.4, 0.2))
        page.insert_text((320.0, 216.0), "Figure 2. A short figure on the right.", fontsize=9)
        page.insert_textbox(fitz.Rect(320.0, 230.0, 560.0, 420.0), COLUMN_PROSE, fontsize=9)
        page.insert_text((60.0, 420.0), "Figure 1. A tall figure on the left.", fontsize=9)

        bbox = crop_boxes(page, tmp_path)["Figure 1"]

        assert bbox[1] < 105.0
        assert bbox[2] < 310.0
    finally:
        doc.close()


def test_figure_labels_join_a_crop_in_any_reading_order(tmp_path: Path) -> None:
    if fitz is None:
        pytest.skip("PyMuPDF is required for figure bbox tests.")
    doc = fitz.open()
    try:
        page = doc.new_page(width=612.0, height=792.0)
        page.draw_rect(fitz.Rect(200.0, 100.0, 290.0, 300.0), fill=(0.2, 0.4, 0.8))
        page.insert_text((175.0, 200.0), "conv", fontsize=8)
        page.insert_text((145.0, 120.0), "pool", fontsize=8)
        page.insert_text((60.0, 320.0), "Figure 1. Stacked network layers side by side here.", fontsize=9)

        bbox = crop_boxes(page, tmp_path)["Figure 1"]

        assert bbox[0] < 145.0
    finally:
        doc.close()


def test_caption_in_the_other_column_does_not_hide_a_table(tmp_path: Path) -> None:
    if fitz is None:
        pytest.skip("PyMuPDF is required for table bbox tests.")
    doc = fitz.open()
    try:
        page = doc.new_page(width=612.0, height=792.0)
        for row in range(6):
            y = 100.0 + row * 12.0
            page.insert_text((60.0, y), f"Detector{row}", fontsize=8)
            for x in (150.0, 200.0, 250.0):
                page.insert_text((x, y), f"{row}.5", fontsize=8)
        page.insert_textbox(
            fitz.Rect(320.0, 150.0, 560.0, 200.0),
            "Figure 4. Error analysis on the right column of this page.",
            fontsize=9,
        )
        page.insert_textbox(
            fitz.Rect(60.0, 190.0, 290.0, 230.0),
            "Table 1. Real-time systems on the benchmark in this column.",
            fontsize=9,
        )

        text = page.get_text(clip=fitz.Rect(crop_boxes(page, tmp_path)["Table 1"]))

        assert "Detector0" in text and "Detector5" in text
    finally:
        doc.close()


def test_table_crop_stops_before_the_next_figure(tmp_path: Path) -> None:
    if fitz is None:
        pytest.skip("PyMuPDF is required for table bbox tests.")
    doc = fitz.open()
    try:
        page = doc.new_page(width=612.0, height=792.0)
        page.insert_text((60.0, 90.0), wide_table_caption(1), fontsize=9)
        add_table_rows(page, 110.0, "Row")
        page.draw_rect(fitz.Rect(60.0, 200.0, 540.0, 360.0), fill=(0.2, 0.4, 0.8))
        for x in (100.0, 200.0, 300.0, 400.0):
            page.insert_text((x, 340.0), "0.5", fontsize=8)
        page.insert_text((60.0, 380.0), "Figure 3. Training curves for every layer count.", fontsize=9)

        assert crop_boxes(page, tmp_path)["Table 1"][3] < 200.0
    finally:
        doc.close()


def test_every_table_on_a_page_with_captions_below_keeps_its_body(tmp_path: Path) -> None:
    if fitz is None:
        pytest.skip("PyMuPDF is required for table bbox tests.")
    doc = fitz.open()
    try:
        page = doc.new_page(width=600.0, height=800.0)
        add_table_rows(page, 80.0, "First")
        page.insert_text((60.0, 165.0), wide_table_caption(1), fontsize=9)
        add_table_rows(page, 190.0, "Second")
        page.insert_text((60.0, 275.0), wide_table_caption(2), fontsize=9)
        add_table_rows(page, 300.0, "Third", rows=8)
        page.insert_text((60.0, 410.0), wide_table_caption(3), fontsize=9)

        crops = table_crop_text(page, tmp_path)

        assert "First0" in crops["Table 1"] and "Second0" not in crops["Table 1"]
        assert "Second0" in crops["Table 2"] and "Third0" not in crops["Table 2"]
    finally:
        doc.close()


def test_every_table_on_a_page_with_captions_above_keeps_its_body(tmp_path: Path) -> None:
    if fitz is None:
        pytest.skip("PyMuPDF is required for table bbox tests.")
    doc = fitz.open()
    try:
        page = doc.new_page(width=600.0, height=800.0)
        page.insert_text((60.0, 80.0), wide_table_caption(1), fontsize=9)
        add_table_rows(page, 100.0, "First", rows=8)
        page.insert_text((60.0, 225.0), wide_table_caption(2), fontsize=9)
        add_table_rows(page, 245.0, "Second")
        page.insert_text((60.0, 340.0), wide_table_caption(3), fontsize=9)
        add_table_rows(page, 360.0, "Third")

        crops = table_crop_text(page, tmp_path)

        assert "First0" in crops["Table 1"] and "Second0" not in crops["Table 1"]
        assert "Second0" in crops["Table 2"] and "First0" not in crops["Table 2"]
    finally:
        doc.close()


def test_stray_row_under_the_last_table_does_not_flip_the_page(tmp_path: Path) -> None:
    if fitz is None:
        pytest.skip("PyMuPDF is required for table bbox tests.")
    doc = fitz.open()
    try:
        page = doc.new_page(width=600.0, height=800.0)
        add_table_rows(page, 80.0, "First", rows=3)
        page.insert_text((60.0, 125.0), wide_table_caption(1), fontsize=9)
        add_table_rows(page, 150.0, "Second")
        page.insert_text((60.0, 235.0), wide_table_caption(2), fontsize=9)
        add_table_rows(page, 260.0, "Stray", rows=1)

        crops = table_crop_text(page, tmp_path)

        assert "First0" in crops["Table 1"] and "Second0" not in crops["Table 1"]
    finally:
        doc.close()


def test_table_crop_ignores_a_page_sized_drawing(tmp_path: Path) -> None:
    if fitz is None:
        pytest.skip("PyMuPDF is required for table bbox tests.")
    doc = fitz.open()
    try:
        page = doc.new_page(width=600.0, height=800.0)
        page.draw_rect(fitz.Rect(0.0, 0.0, 600.0, 500.0), color=(0.9, 0.9, 0.9))
        page.insert_text((60.0, 300.0), wide_table_caption(1), fontsize=9)
        add_table_rows(page, 320.0, "Row")

        assert crop_boxes(page, tmp_path)["Table 1"][1] > 290.0
    finally:
        doc.close()


@pytest.mark.parametrize("chinese_first", [True, False], ids=["chinese-first", "english-first"])
def test_bilingual_table_captions_both_crop_the_table_below(
    tmp_path: Path, chinese_first: bool
) -> None:
    if fitz is None:
        pytest.skip("PyMuPDF is required for table bbox tests.")
    doc = fitz.open()
    try:
        page = doc.new_page(width=600.0, height=800.0)
        page.insert_textbox(fitz.Rect(60.0, 60.0, 540.0, 200.0), SIDE_PROSE, fontsize=9)
        chinese = "表1　热障涂层材料的性能"
        english = "Table 1　Performance of thermal barrier coating materials"
        captions = (chinese, english) if chinese_first else (english, chinese)
        for y, text in zip((230.0, 244.0), captions):
            page.insert_text((180.0, y), text, fontsize=9, fontname="china-s")
        add_table_rows(page, 270.0, "Row")

        crops = table_crop_text(page, tmp_path)

        assert set(crops) == {"表1", "Table 1"}
        for label, text in crops.items():
            assert "Row0" in text and "Row5" in text, label
            assert "running text" not in text, label
    finally:
        doc.close()


def test_text_box_figure_is_kept_whole_and_inside_its_column(tmp_path: Path) -> None:
    if fitz is None:
        pytest.skip("PyMuPDF is required for figure bbox tests.")
    doc = fitz.open()
    try:
        page = doc.new_page(width=612.0, height=792.0)
        for row in range(30):
            y = 100.0 + row * 12.0
            page.insert_text((85.0, y), "3x3 conv, 64", fontsize=6)
        for y in range(240, 470, 40):
            page.draw_rect(fitz.Rect(150.0, y, 280.0, y + 20.0), fill=(0.8, 0.9, 1.0))
        page.insert_textbox(
            fitz.Rect(320.0, 100.0, 560.0, 300.0), COLUMN_PROSE, fontsize=9
        )
        for row in range(8):
            page.insert_text((320.0, 330.0 + row * 12.0), "A short line of text.", fontsize=9)
        page.insert_text((60.0, 490.0), "Figure 3. Example network architectures here.", fontsize=9)

        bbox = crop_boxes(page, tmp_path)["Figure 3"]

        assert bbox[0] < 90.0 and bbox[1] < 100.0
        assert bbox[2] < 310.0
    finally:
        doc.close()


def test_short_caption_keeps_the_rest_of_its_column(tmp_path: Path) -> None:
    if fitz is None:
        pytest.skip("PyMuPDF is required for figure bbox tests.")
    doc = fitz.open()
    try:
        page = doc.new_page(width=612.0, height=792.0)
        page.draw_rect(fitz.Rect(60.0, 100.0, 150.0, 300.0), fill=(0.2, 0.4, 0.8))
        page.draw_rect(fitz.Rect(180.0, 100.0, 290.0, 300.0), fill=(0.8, 0.4, 0.2))
        page.insert_textbox(fitz.Rect(320.0, 100.0, 560.0, 330.0), COLUMN_PROSE, fontsize=9)
        page.insert_text((60.0, 320.0), "Figure 1. Short.", fontsize=9)

        assert crop_boxes(page, tmp_path)["Figure 1"][2] > 285.0
    finally:
        doc.close()


def test_long_label_list_inside_a_figure_does_not_fill_a_column(tmp_path: Path) -> None:
    if fitz is None:
        pytest.skip("PyMuPDF is required for figure bbox tests.")
    doc = fitz.open()
    try:
        page = doc.new_page(width=612.0, height=792.0)
        page.draw_rect(fitz.Rect(60.0, 100.0, 290.0, 500.0), fill=(0.2, 0.4, 0.8))
        page.draw_rect(fitz.Rect(320.0, 100.0, 480.0, 500.0), fill=(0.8, 0.4, 0.2))
        genes = "\n".join(["CD69 Mki67 Lag3 Tigit Havcr2 Cd44 Sell Ccr7 Tcf7"] * 12)
        page.insert_textbox(
            fitz.Rect(490.0, 110.0, 560.0, 490.0), genes, fontsize=4, color=(0, 0, 0)
        )
        page.insert_text((60.0, 520.0), "Extended Data Fig. 6: See next page.", fontsize=9)

        assert crop_boxes(page, tmp_path)["Extended Data Fig. 6"][2] > 470.0
    finally:
        doc.close()


def test_figure_crop_leaves_the_running_header_out(tmp_path: Path) -> None:
    if fitz is None:
        pytest.skip("PyMuPDF is required for figure bbox tests.")
    doc = fitz.open()
    try:
        page = doc.new_page(width=595.0, height=791.0)
        page.insert_text((40.0, 34.0), "Article", fontsize=12)
        page.draw_rect(fitz.Rect(40.0, 60.0, 290.0, 300.0), fill=(0.2, 0.4, 0.8))
        page.insert_text((50.0, 50.0), "panel", fontsize=7)
        page.insert_text((40.0, 320.0), "Fig. 2 | A figure at the top of the page.", fontsize=7)

        assert crop_boxes(page, tmp_path)["Fig. 2"][1] > 34.0
    finally:
        doc.close()


def test_figure_crop_stops_at_prose_above_it_in_the_column(tmp_path: Path) -> None:
    if fitz is None:
        pytest.skip("PyMuPDF is required for figure bbox tests.")
    doc = fitz.open()
    try:
        page = doc.new_page(width=595.0, height=791.0)
        page.draw_rect(fitz.Rect(40.0, 60.0, 555.0, 200.0), fill=(0.2, 0.4, 0.8))
        page.insert_text((40.0, 215.0), "Fig. 3 | A figure across the page.", fontsize=7)
        page.insert_textbox(fitz.Rect(320.0, 230.0, 560.0, 420.0), COLUMN_PROSE, fontsize=9)
        page.draw_rect(fitz.Rect(320.0, 440.0, 560.0, 640.0), fill=(0.8, 0.3, 0.2))
        page.insert_text((320.0, 655.0), "Fig. 4 | A figure in the right column.", fontsize=7)

        assert crop_boxes(page, tmp_path)["Fig. 4"][1] > 400.0
    finally:
        doc.close()


def test_text_inside_a_framed_figure_is_not_column_prose(tmp_path: Path) -> None:
    if fitz is None:
        pytest.skip("PyMuPDF is required for figure bbox tests.")
    doc = fitz.open()
    try:
        page = doc.new_page(width=595.0, height=791.0)
        page.draw_rect(fitz.Rect(315.0, 60.0, 565.0, 400.0), color=(0.2, 0.4, 0.8))
        page.insert_textbox(fitz.Rect(320.0, 180.0, 560.0, 390.0), COLUMN_PROSE, fontsize=9)
        page.insert_text((320.0, 420.0), "Figure 1. Example text inside a frame.", fontsize=7)

        assert crop_boxes(page, tmp_path)["Figure 1"][1] < 100.0
    finally:
        doc.close()


def test_blank_page_top_above_a_caption_is_not_a_figure(tmp_path: Path) -> None:
    if fitz is None:
        pytest.skip("PyMuPDF is required for figure bbox tests.")
    doc = fitz.open()
    try:
        page = doc.new_page(width=595.0, height=791.0)
        page.insert_text((320.0, 100.0), "Figure 2. A caption at the top of its column.", fontsize=7)

        assert "Figure 2" not in crop_boxes(page, tmp_path)
    finally:
        doc.close()


def test_figure_crop_ignores_paths_hidden_by_a_clip(tmp_path: Path) -> None:
    if fitz is None:
        pytest.skip("PyMuPDF is required for figure bbox tests.")
    doc = fitz.open()
    try:
        page = doc.new_page(width=595.0, height=791.0)
        xref = doc.get_new_xref()
        doc.update_object(xref, "<<>>")
        doc.update_stream(xref, b"q 40 440 250 200 re W n 2 w 60 780 m 200 480 l S Q")
        page.set_contents(xref)
        page.insert_text((40.0, 370.0), "Figure 3. A chart whose line leaves its axes.", fontsize=7)

        assert crop_boxes(page, tmp_path)["Figure 3"][1] > 100.0
    finally:
        doc.close()


def test_grow_table_region_allows_gap_between_header_and_data_rows() -> None:
    if fitz is None:
        pytest.skip("PyMuPDF is required for page rect construction.")
    page = type("Page", (), {"rect": fitz.Rect(0.0, 0.0, 600.0, 800.0)})()
    caption = {"bbox": (312.0, 74.0, 540.0, 114.0)}
    rows = [
        {
            "bbox": (316.0, 121.0, 534.0, 128.0),
            "members": [{"bbox": (316.0 + i * 40.0, 121.0, 346.0 + i * 40.0, 128.0), "text": str(i)} for i in range(5)],
            "text": "Source Target A B C D",
        },
        {
            "bbox": (316.0, 148.0, 520.0, 155.0),
            "members": [{"bbox": (316.0 + i * 40.0, 148.0, 346.0 + i * 40.0, 155.0), "text": str(i)} for i in range(5)],
            "text": "CREMA-D 91.1 79.9 30.7 25.8",
        },
    ]

    accepted, data_rows = _grow_table_region(
        page,
        caption,
        rows,
        [],
        direction="down",
        upper_bound=0.0,
        lower_bound=400.0,
    )

    assert len(accepted) == 2
    assert data_rows == 2


def test_grow_table_region_stops_at_single_member_prose_after_data() -> None:
    if fitz is None:
        pytest.skip("PyMuPDF is required for page rect construction.")
    page = type("Page", (), {"rect": fitz.Rect(0.0, 0.0, 600.0, 800.0)})()
    caption = {"bbox": (312.0, 74.0, 540.0, 114.0)}
    rows = [
        {
            "bbox": (316.0, 121.0, 534.0, 128.0),
            "members": [{"bbox": (316.0 + i * 40.0, 121.0, 346.0 + i * 40.0, 128.0), "text": str(i)} for i in range(5)],
            "text": "Source Target A B C D",
        },
        {
            "bbox": (316.0, 132.0, 520.0, 139.0),
            "members": [{"bbox": (316.0 + i * 40.0, 132.0, 346.0 + i * 40.0, 139.0), "text": str(i)} for i in range(5)],
            "text": "CREMA-D 91.1 79.9 30.7 25.8",
        },
        {
            "bbox": (312.0, 150.0, 540.0, 159.0),
            "members": [{"bbox": (312.0, 150.0, 540.0, 159.0), "text": "on CREMA-D, 86.6. The other corpus improves"}],
            "text": "on CREMA-D, 86.6. The other corpus improves",
        },
    ]

    accepted, data_rows = _grow_table_region(
        page,
        caption,
        rows,
        [(312.0, 150.0, 540.0, 220.0, "on CREMA-D, 86.6. The other corpus improves")],
        direction="down",
        upper_bound=0.0,
        lower_bound=400.0,
    )

    assert len(accepted) == 2
    assert data_rows == 2


def test_quality_classification_rejects_table_without_body_rows() -> None:
    signals = _classify_visual_quality(
        kind="table",
        page_coverage_ratio=0.12,
        visual_rect_count=2,
        visual_body_ratio=0.2,
        paragraph_text_chars=20,
        table_body_rows=0,
        caption_text_chars=80,
    )

    assert signals["visual_quality_status"] == "reject"
    assert "table_body_missing" in signals["quality_reason_codes"]


def test_quality_classification_rejects_caption_only_crop() -> None:
    signals = _classify_visual_quality(
        kind="table",
        page_coverage_ratio=0.08,
        visual_rect_count=0,
        visual_body_ratio=0.01,
        paragraph_text_chars=0,
        table_body_rows=1,
        caption_text_chars=120,
    )

    assert signals["visual_quality_status"] == "reject"
    assert "caption_only_suspected" in signals["quality_reason_codes"]


def test_quality_classification_accepts_dense_table_text_as_table_body() -> None:
    signals = _classify_visual_quality(
        kind="table",
        page_coverage_ratio=0.14,
        visual_rect_count=11,
        visual_body_ratio=0.029,
        paragraph_text_chars=1058,
        table_body_rows=22,
        caption_text_chars=80,
    )

    assert signals["visual_quality_status"] == "usable"
    assert "table_text_contamination_suspected" not in signals["quality_reason_codes"]


def test_quality_classification_rejects_weak_table_with_paragraph_text_contamination() -> None:
    signals = _classify_visual_quality(
        kind="table",
        page_coverage_ratio=0.14,
        visual_rect_count=2,
        visual_body_ratio=0.05,
        paragraph_text_chars=620,
        table_body_rows=1,
        caption_text_chars=30,
    )

    assert signals["visual_quality_status"] == "reject"
    assert "table_text_contamination_suspected" in signals["quality_reason_codes"]


def test_quality_classification_rejects_table_with_dense_prose_contamination() -> None:
    signals = _classify_visual_quality(
        kind="table",
        page_coverage_ratio=0.09,
        visual_rect_count=0,
        visual_body_ratio=0.0,
        paragraph_text_chars=1074,
        table_body_rows=3,
        caption_text_chars=182,
    )

    assert signals["visual_quality_status"] == "reject"
    assert "table_text_contamination_suspected" in signals["quality_reason_codes"]


def test_quality_classification_accepts_structured_table_with_long_cell_text() -> None:
    signals = _classify_visual_quality(
        kind="table",
        page_coverage_ratio=0.14,
        visual_rect_count=4,
        visual_body_ratio=0.18,
        paragraph_text_chars=620,
        table_body_rows=6,
        caption_text_chars=80,
    )

    assert signals["visual_quality_status"] == "usable"
    assert "table_text_contamination_suspected" not in signals["quality_reason_codes"]


def test_quality_classification_accepts_clean_wide_table_without_vector_lines() -> None:
    signals = _classify_visual_quality(
        kind="table",
        page_coverage_ratio=0.09,
        visual_rect_count=0,
        visual_body_ratio=0.0,
        paragraph_text_chars=523,
        table_body_rows=4,
        caption_text_chars=281,
    )

    assert signals["visual_quality_status"] == "usable"
    assert "table_text_contamination_suspected" not in signals["quality_reason_codes"]


def test_quality_classification_rejects_table_covering_other_caption() -> None:
    signals = _classify_visual_quality(
        kind="table",
        page_coverage_ratio=0.18,
        visual_rect_count=6,
        visual_body_ratio=0.22,
        paragraph_text_chars=40,
        table_body_rows=8,
        caption_text_chars=90,
        other_caption_labels=["Table 8"],
    )

    assert signals["visual_quality_status"] == "reject"
    assert signals["other_caption_labels"] == ["Table 8"]
    assert "multiple_caption_regions_suspected" in signals["quality_reason_codes"]


def test_quality_classification_rejects_figure_covering_other_caption() -> None:
    signals = _classify_visual_quality(
        kind="figure",
        page_coverage_ratio=0.22,
        visual_rect_count=8,
        visual_body_ratio=0.18,
        paragraph_text_chars=40,
        table_body_rows=0,
        caption_text_chars=80,
        other_caption_labels=["Figure 4"],
    )

    assert signals["visual_quality_status"] == "reject"
    assert signals["other_caption_labels"] == ["Figure 4"]
    assert "multiple_caption_regions_suspected" in signals["quality_reason_codes"]


def test_unique_figure_asset_filename_prevents_same_label_overwrite() -> None:
    used: set[str] = set()

    first = _unique_figure_asset_filename(5, "Figure 3", used)
    second = _unique_figure_asset_filename(5, "Figure 3", used)
    third = _unique_figure_asset_filename(5, "Figure 3", used)

    assert first == "page_005_fig_figure_3.png"
    assert second == "page_005_fig_figure_3_2.png"
    assert third == "page_005_fig_figure_3_3.png"
    assert used == {first, second, third}


def test_other_caption_labels_for_crop_detects_substantial_overlap() -> None:
    current = {"label": "Table 7", "bbox": (10.0, 10.0, 80.0, 24.0)}
    other = {"label": "Table 8", "bbox": (12.0, 120.0, 82.0, 136.0)}

    labels = _other_caption_labels_for_crop([current, other], current, (0.0, 0.0, 100.0, 140.0))

    assert labels == ["Table 8"]


def test_other_caption_labels_for_crop_detects_partial_label_line_overlap() -> None:
    current = {"label": "Figure 18", "bbox": (370.0, 190.0, 506.0, 200.0)}
    other = {
        "label": "Figure 16",
        "bbox": (54.0, 200.0, 294.0, 234.0),
        "label_bbox": (54.0, 200.0, 294.0, 210.0),
    }

    labels = _other_caption_labels_for_crop(
        [current, other],
        current,
        (60.0, 67.0, 554.0, 206.5),
    )

    assert labels == ["Figure 16"]


def test_quality_classification_accepts_clean_table_crop() -> None:
    signals = _classify_visual_quality(
        kind="table",
        page_coverage_ratio=0.16,
        visual_rect_count=5,
        visual_body_ratio=0.16,
        paragraph_text_chars=70,
        table_body_rows=7,
        caption_text_chars=70,
        other_caption_labels=[],
    )

    assert signals["visual_quality_status"] == "usable"
    assert signals["quality_reason_codes"] == []


def test_quality_classification_rejects_large_text_page_crop() -> None:
    signals = _classify_visual_quality(
        kind="figure",
        page_coverage_ratio=0.82,
        visual_rect_count=1,
        visual_body_ratio=0.02,
        paragraph_text_chars=900,
        table_body_rows=0,
        caption_text_chars=50,
    )

    assert signals["visual_quality_status"] == "reject"
    assert "large_text_block_suspected" in signals["quality_reason_codes"]
    assert "oversized_page_crop" in signals["quality_reason_codes"]


def test_quality_classification_accepts_normal_chart_crop() -> None:
    signals = _classify_visual_quality(
        kind="figure",
        page_coverage_ratio=0.24,
        visual_rect_count=6,
        visual_body_ratio=0.28,
        paragraph_text_chars=30,
        table_body_rows=0,
        caption_text_chars=80,
    )

    assert signals["visual_quality_status"] == "usable"
    assert signals["quality_reason_codes"] == []


def test_quality_classification_accepts_visual_dense_figure_with_embedded_text() -> None:
    signals = _classify_visual_quality(
        kind="figure",
        page_coverage_ratio=0.24,
        visual_rect_count=27,
        visual_body_ratio=0.8,
        paragraph_text_chars=760,
        table_body_rows=0,
        caption_text_chars=460,
    )

    assert signals["visual_quality_status"] == "usable"
    assert "large_text_block_suspected" not in signals["quality_reason_codes"]


def test_extract_pdf_assets_reuses_persisted_caption_anchors_when_provenance_matches(
    tmp_path: Path, monkeypatch
) -> None:
    import extract_pdf_assets
    import extract_source_text

    pdf_path = tmp_path / "paper.pdf"
    write_captioned_figure_pdf(pdf_path)
    fetch_path = tmp_path / "fetch.json"
    write_fetch_input(fetch_path, pdf_path, title="Caption Anchor Reuse")

    manifest_path = tmp_path / "paper_source_manifest.json"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "extract_source_text.py",
            "--input",
            str(fetch_path),
            "--output",
            str(manifest_path),
        ],
    )
    extract_source_text.main()

    def fail_if_called(_doc):
        raise AssertionError("select_caption_blocks should not run when manifest matches")

    monkeypatch.setattr(extract_pdf_assets, "select_caption_blocks", fail_if_called)
    output_path = tmp_path / "assets.json"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "extract_pdf_assets.py",
            "--input",
            str(fetch_path),
            "--source-manifest",
            str(manifest_path),
            "--output",
            str(output_path),
            "--assets-dir",
            str(tmp_path / "assets"),
        ],
    )
    extract_pdf_assets.main()

    payload = json.loads(output_path.read_text(encoding="utf-8"))
    assert [asset["label"] for asset in payload["figure_assets"]] == ["Figure 1"]


@pytest.mark.parametrize(
    "mutation",
    [
        "missing_file",
        "mismatched_sha256",
        "empty_sha256",
        "mismatched_total_pages",
        "corrupt_caption_anchors",
        "invalid_json",
        "non_object_json",
        "unhashable_kind",
        "overflow_bbox",
    ],
)
def test_extract_pdf_assets_falls_back_on_missing_or_mismatched_source_manifest(
    tmp_path: Path, monkeypatch, mutation: str
) -> None:
    import extract_pdf_assets
    import extract_source_text

    pdf_path = tmp_path / "paper.pdf"
    write_captioned_figure_pdf(pdf_path)
    fetch_path = tmp_path / "fetch.json"
    write_fetch_input(fetch_path, pdf_path, title="Manifest Fallback")

    manifest_path = tmp_path / "paper_source_manifest.json"
    if mutation != "missing_file":
        monkeypatch.setattr(
            sys,
            "argv",
            [
                "extract_source_text.py",
                "--input",
                str(fetch_path),
                "--output",
                str(manifest_path),
            ],
        )
        extract_source_text.main()
        if mutation == "invalid_json":
            manifest_path.write_text("{corrupt json", encoding="utf-8")
        elif mutation == "non_object_json":
            manifest_path.write_text("[]", encoding="utf-8")
        else:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            if mutation == "mismatched_sha256":
                manifest["source_sha256"] = "0" * 64
            elif mutation == "empty_sha256":
                manifest["source_sha256"] = ""
            elif mutation == "mismatched_total_pages":
                manifest["pdf"]["total_pages"] = 99
            elif mutation == "corrupt_caption_anchors":
                manifest["caption_anchors"] = {"schema_version": 999, "by_page": {}}
            elif mutation == "unhashable_kind":
                manifest["caption_anchors"]["by_page"]["1"][0]["kind"] = ["figure"]
            elif mutation == "overflow_bbox":
                manifest["caption_anchors"]["by_page"]["1"][0]["bbox"] = [0, 0, 10, 10**400]
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    fallback_calls = 0
    real_select = extract_pdf_assets.select_caption_blocks

    def counting_select(doc):
        nonlocal fallback_calls
        fallback_calls += 1
        return real_select(doc)

    monkeypatch.setattr(extract_pdf_assets, "select_caption_blocks", counting_select)
    output_path = tmp_path / "assets.json"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "extract_pdf_assets.py",
            "--input",
            str(fetch_path),
            "--source-manifest",
            str(manifest_path),
            "--output",
            str(output_path),
            "--assets-dir",
            str(tmp_path / "assets"),
        ],
    )
    extract_pdf_assets.main()

    payload = json.loads(output_path.read_text(encoding="utf-8"))
    assert fallback_calls == 1
    assert [asset["label"] for asset in payload["figure_assets"]] == ["Figure 1"]


def test_extract_pdf_assets_falls_back_when_pdf_bytes_change_with_stale_record_sha256(
    tmp_path: Path, monkeypatch
) -> None:
    import extract_pdf_assets
    import extract_source_text

    pdf_path = tmp_path / "paper.pdf"
    write_captioned_figure_pdf(pdf_path)
    fetch_path = tmp_path / "fetch.json"
    write_fetch_input(fetch_path, pdf_path, title="Stale Record SHA256")

    manifest_path = tmp_path / "paper_source_manifest.json"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "extract_source_text.py",
            "--input",
            str(fetch_path),
            "--output",
            str(manifest_path),
        ],
    )
    extract_source_text.main()

    doc = fitz.open()
    try:
        page = doc.new_page(width=600.0, height=800.0)
        page.draw_rect(fitz.Rect(80.0, 100.0, 520.0, 320.0), fill=(0.2, 0.5, 0.7))
        page.insert_text((80.0, 340.0), "Figure 2. Replaced PDF with same page count.", fontsize=10)
        doc.save(pdf_path)
    finally:
        doc.close()

    fallback_calls = 0
    real_select = extract_pdf_assets.select_caption_blocks

    def counting_select(opened_doc):
        nonlocal fallback_calls
        fallback_calls += 1
        return real_select(opened_doc)

    monkeypatch.setattr(extract_pdf_assets, "select_caption_blocks", counting_select)
    output_path = tmp_path / "assets.json"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "extract_pdf_assets.py",
            "--input",
            str(fetch_path),
            "--source-manifest",
            str(manifest_path),
            "--output",
            str(output_path),
            "--assets-dir",
            str(tmp_path / "assets"),
        ],
    )
    extract_pdf_assets.main()

    payload = json.loads(output_path.read_text(encoding="utf-8"))
    assert fallback_calls == 1
    assert [asset["label"] for asset in payload["figure_assets"]] == ["Figure 2"]


@pytest.mark.parametrize("disable_attr", ["Image", "ImageDraw"])
def test_render_grid_preview_falls_back_to_mupdf_when_pil_unavailable(
    monkeypatch, disable_attr: str
) -> None:
    if fitz is None:
        pytest.skip("PyMuPDF is required for grid preview tests.")
    import extract_pdf_assets

    monkeypatch.setattr(extract_pdf_assets, disable_attr, None)
    doc = fitz.open()
    try:
        page = doc.new_page(width=600.0, height=800.0)
        png_bytes = extract_pdf_assets._render_grid_preview(
            page, extract_pdf_assets.PAGE_PREVIEW_DPI
        )
    finally:
        doc.close()

    blank = fitz.Pixmap(png_bytes)
    assert (blank.width, blank.height) == (800, 1067)
    white = (255, 255, 255)
    for fraction in (0.1, 0.5, 0.9):
        x, y = int(blank.width * fraction), int(blank.height * fraction)
        assert {blank.pixel(x - 1, 355), blank.pixel(x, 355)} != {white}
        assert {blank.pixel(267, y - 1), blank.pixel(267, y)} != {white}
    assert blank.pixel(440, 587) == white


def test_page_layout_cache_reads_text_dict_once_per_page() -> None:
    if fitz is None:
        pytest.skip("PyMuPDF is required for layout cache tests.")
    import extract_pdf_assets

    doc = fitz.open()
    try:
        page = doc.new_page(width=600.0, height=800.0)
        page.insert_textbox(
            fitz.Rect(72, 100, 520, 260),
            " ".join(["This paragraph is running prose for cache testing."] * 10),
            fontsize=10,
        )
        dict_calls = 0

        class CountingPageProxy:
            def __init__(self, inner) -> None:
                self._inner = inner

            def __getattr__(self, name: str):
                return getattr(self._inner, name)

            def get_text(self, *args, **kwargs):
                nonlocal dict_calls
                if args and args[0] == "dict":
                    dict_calls += 1
                return self._inner.get_text(*args, **kwargs)

        proxy = CountingPageProxy(page)
        layout = extract_pdf_assets.PageLayoutCache(proxy)
        _ = layout.text_lines
        _ = layout.rows
        _ = layout.body_text_blocks
        _ = layout.paragraph_blocks()
        _ = layout.paragraph_blocks(exclude_cell_blocks=True)
        _ = layout.top_line_keys
        _ = _count_paragraph_text_chars_in_bbox(
            proxy, (0.0, 0.0, 600.0, 400.0), (0.0, 0.0, 10.0, 10.0), layout=layout
        )

        assert dict_calls == 1
    finally:
        doc.close()


def test_non_zero_page_origin_crop_from_page_image_aligns_with_bbox() -> None:
    if fitz is None:
        pytest.skip("PyMuPDF is required for page-origin crop tests.")
    import extract_pdf_assets

    if extract_pdf_assets.Image is None:
        pytest.skip("PIL is required for single-render page cropping.")

    doc = fitz.open()
    try:
        page = doc.new_page(width=600.0, height=800.0)
        page.set_cropbox(fitz.Rect(60.0, 80.0, 560.0, 760.0))
        box = (120.0, 160.0, 320.0, 280.0)
        page.draw_rect(fitz.Rect(*box), fill=(0.1, 0.3, 0.8), color=(0.1, 0.3, 0.8))

        page_image = extract_pdf_assets._render_page_image(
            page, extract_pdf_assets.PAGE_PREVIEW_DPI
        )
        cropped_bytes = extract_pdf_assets._crop_from_page_image(
            page_image, page.rect, box, extract_pdf_assets.PAGE_PREVIEW_DPI
        )
        pix = fitz.Pixmap(cropped_bytes)
        center = pix.pixel(pix.width // 2, pix.height // 2)
        assert center != (255, 255, 255)
        assert center[2] > center[0]
    finally:
        doc.close()
