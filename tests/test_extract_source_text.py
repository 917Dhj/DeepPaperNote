from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import extract_source_text
import pytest

try:
    import fitz  # type: ignore
except ImportError:  # pragma: no cover
    fitz = None


PROJECT_ROOT = Path(__file__).resolve().parents[1]
EXTRACT_SOURCE_SCRIPT = PROJECT_ROOT / "skills" / "deeppapernote" / "scripts" / "extract_source_text.py"


def write_test_pdf(path: Path, pages: list[str]) -> None:
    if fitz is None:
        pytest.skip("PyMuPDF is required for PDF source extraction tests.")
    doc = fitz.open()
    try:
        for text in pages:
            page = doc.new_page()
            page.insert_text((72, 72), text)
        doc.save(path)
    finally:
        doc.close()


def run_extract_source(input_path: Path, output_path: Path, *extra: str) -> dict:
    payload = json.loads(input_path.read_text(encoding="utf-8"))
    if "identity_contract" not in payload:
        payload["status"] = "ok"
        payload["script"] = "fetch_pdf.py"
        payload["identity_contract"] = {
            "artifact_type": "canonical_identity",
            "schema_version": 2,
            "paper_id": payload.get("paper_id", "paper:test"),
            "identity_verdict": "accepted",
            "work_level_identity": {"title": payload.get("title", "")},
        }
        input_path.write_text(json.dumps(payload), encoding="utf-8")
    subprocess.run(
        [
            sys.executable,
            str(EXTRACT_SOURCE_SCRIPT),
            "--input",
            str(input_path),
            "--output",
            str(output_path),
            *extra,
        ],
        check=True,
    )
    return json.loads(output_path.read_text(encoding="utf-8"))


def test_extract_raw_sections_closes_previous_section_at_page_leading_heading() -> None:
    pages = [
        {"page": 1, "text": "Introduction\nPrior section body."},
        {
            "page": 2,
            "text": "\n\nMethods\nNew section body.\nFigure 1: Method overview",
        },
    ]

    sections = extract_source_text.extract_raw_sections(pages)
    introduction = next(section for section in sections if section["kind"] == "introduction")
    method = next(section for section in sections if section["kind"] == "method")

    assert (introduction["page_start"], introduction["page_end"]) == (1, 1)
    assert (method["page_start"], method["page_end"]) == (2, 2)
    assert extract_source_text.section_ids_for_page(sections, 2) == [method["section_id"]]
    assert (
        extract_source_text.caption_manifest(pages, sections)["figures"][0]["section_id"]
        == method["section_id"]
    )


def test_extract_raw_sections_keeps_overlap_for_mid_page_heading() -> None:
    pages = [
        {"page": 1, "text": "Introduction\nPrior section body."},
        {
            "page": 2,
            "text": "Introduction continues on this page.\nMethods\nNew section body.",
        },
    ]

    sections = extract_source_text.extract_raw_sections(pages)
    introduction = next(section for section in sections if section["kind"] == "introduction")
    method = next(section for section in sections if section["kind"] == "method")

    assert (introduction["page_start"], introduction["page_end"]) == (1, 2)
    assert (method["page_start"], method["page_end"]) == (2, 2)
    assert extract_source_text.section_ids_for_page(sections, 2) == [
        introduction["section_id"],
        method["section_id"],
    ]


def test_extract_source_text_defaults_to_all_pages_and_jsonl(tmp_path: Path) -> None:
    pdf_path = tmp_path / "paper.pdf"
    pages = [
        "Abstract\nWe propose a raw-source extraction test.",
        "Introduction\nThis paper tests all-page extraction.",
        "Method\nThe method keeps full source text. L = -log p(y|x).",
        "Experiment\nFigure 1: System overview\nTable 1. Main results",
    ]
    pages.extend(f"Appendix page {index}" for index in range(5, 36))
    write_test_pdf(pdf_path, pages)

    input_path = tmp_path / "fetch.json"
    manifest_path = tmp_path / "paper_source_manifest.json"
    input_path.write_text(
        json.dumps({"paper_id": "paper:raw", "title": "Raw Paper", "pdf_path": str(pdf_path)}),
        encoding="utf-8",
    )

    manifest = run_extract_source(input_path, manifest_path)
    raw_sections_path = tmp_path / "paper_raw_sections.jsonl"

    assert manifest["coverage"]["total_pages"] == 35
    assert manifest["coverage"]["text_pages_extracted"] == 35
    assert manifest["coverage"]["text_truncated"] is False
    assert manifest["raw_sections_path"] == str(raw_sections_path.resolve())
    assert raw_sections_path.exists()
    raw_records = [
        json.loads(line)
        for line in raw_sections_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert any(
        record["kind"] == "method" and "full source text" in record["text"]
        for record in raw_records
    )
    assert manifest["captions"]["figures"][0]["id"] == "Figure 1"
    assert manifest["captions"]["tables"][0]["id"] == "Table 1"
    assert manifest["math_index"]


def test_extract_source_text_explicit_truncation_is_marked(tmp_path: Path) -> None:
    pdf_path = tmp_path / "paper.pdf"
    write_test_pdf(pdf_path, [f"Method\nPage {index}" for index in range(1, 8)])

    input_path = tmp_path / "fetch.json"
    manifest_path = tmp_path / "run_source_manifest.json"
    input_path.write_text(
        json.dumps(
            {"paper_id": "paper:truncated", "title": "Truncated Paper", "pdf_path": str(pdf_path)}
        ),
        encoding="utf-8",
    )

    manifest = run_extract_source(input_path, manifest_path, "--max-pages", "3")

    assert manifest["coverage"]["total_pages"] == 7
    assert manifest["coverage"]["text_pages_extracted"] == 3
    assert manifest["coverage"]["text_truncated"] is True
    assert all(page["page"] <= 3 for page in manifest["pages"])


def test_extract_source_text_full_text_markdown_is_derived_from_jsonl(tmp_path: Path) -> None:
    pdf_path = tmp_path / "paper.pdf"
    write_test_pdf(pdf_path, ["Abstract\nA source note.", "Conclusion\nDone."])

    input_path = tmp_path / "fetch.json"
    manifest_path = tmp_path / "paper_source_manifest.json"
    full_text_path = tmp_path / "paper_full_text.md"
    input_path.write_text(
        json.dumps(
            {"paper_id": "paper:markdown", "title": "Markdown Paper", "pdf_path": str(pdf_path)}
        ),
        encoding="utf-8",
    )

    manifest = run_extract_source(
        input_path,
        manifest_path,
        "--full-text-output",
        str(full_text_path),
    )
    raw_sections_path = Path(manifest["raw_sections_path"])
    raw_text = "\n".join(
        json.loads(line)["text"]
        for line in raw_sections_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    )
    markdown = full_text_path.read_text(encoding="utf-8")

    assert manifest["full_text_md_path"] == str(full_text_path.resolve())
    assert "A source note." in raw_text
    assert "A source note." in markdown


def test_extract_source_text_binds_locations_to_source_manifestation(tmp_path: Path) -> None:
    pdf_path = tmp_path / "local_preprint.pdf"
    write_test_pdf(
        pdf_path,
        [
            "Abstract\nThis is the actually read source manifestation.",
            "Method\nFigure 1: Source manifestation diagram",
        ],
    )

    input_path = tmp_path / "fetch.json"
    manifest_path = tmp_path / "paper_source_manifest.json"
    input_path.write_text(
        json.dumps(
            {
                "status": "ok",
                "script": "fetch_pdf.py",
                "paper_id": "doi:10.1234/published",
                "title": "Published Work-Level Title",
                "pdf_path": str(pdf_path),
                "identity_contract": {
                    "artifact_type": "canonical_identity",
                    "schema_version": 2,
                    "paper_id": "doi:10.1234/published",
                    "identity_verdict": "accepted_with_warnings",
                    "work_level_identity": {
                        "title": "Published Work-Level Title",
                        "doi": "10.1234/published",
                    },
                    "source_manifestation": {
                        "source_kind": "local_pdf",
                        "title": "Local Preprint Title",
                        "local_pdf_path": str(pdf_path),
                        "source_url": str(pdf_path),
                    },
                    "equivalence_decision": {
                        "status": "equivalent",
                        "reason": "title_author_or_abstract_supports_equivalence",
                        "location_binding": "source_manifestation",
                        "evidence": [],
                    },
                    "warnings": [
                        {
                            "reason": "source_manifestation_year_differs_from_work_identity",
                            "scope": "metadata",
                            "impact": "avoid_over_specific_year_claims",
                        }
                    ],
                },
                "source_manifestation": {
                    "source_kind": "local_pdf",
                    "title": "Local Preprint Title",
                    "local_pdf_path": str(pdf_path),
                    "source_url": str(pdf_path),
                },
            }
        ),
        encoding="utf-8",
    )

    manifest = run_extract_source(input_path, manifest_path)

    assert manifest["identity_contract"]["work_level_identity"]["title"] == (
        "Published Work-Level Title"
    )
    assert manifest["identity_contract"]["identity_verdict"] == "accepted_with_warnings"
    assert manifest["identity_contract"]["source_manifestation"]["title"] == (
        "Local Preprint Title"
    )
    assert manifest["identity_contract"]["warnings"] == [
        {
            "reason": "source_manifestation_year_differs_from_work_identity",
            "scope": "metadata",
            "impact": "avoid_over_specific_year_claims",
        }
    ]
    assert manifest["identity_contract"]["equivalence_decision"]["location_binding"] == (
        "source_manifestation"
    )
    assert manifest["source_manifestation"]["local_pdf_path"] == str(pdf_path)
    assert manifest["pdf"]["path"] == str(pdf_path.resolve())
    assert manifest["pages"][1]["page"] == 2
    assert manifest["captions"]["figures"][0]["page"] == 2


GARBLED_LINE = "!!\"\"!!!!# # $ # \" $ !! % !\"#$%& %&'()**&+,-)./0,1'23 4&05!\"!%&5!! %&6)78"


def write_text_pdf(path: Path, lines: list[str], **options: object) -> None:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_textbox(fitz.Rect(50, 50, 550, 750), "\n".join(lines), fontsize=10, **options)
    doc.save(path)
    doc.close()


def run_extraction(tmp_path: Path, pdf_path: Path) -> tuple[subprocess.CompletedProcess, dict]:
    input_path = tmp_path / "fetch.json"
    output_path = tmp_path / "manifest.json"
    input_path.write_text(
        json.dumps(
            {
                "status": "ok",
                "script": "fetch_pdf.py",
                "paper_id": "paper:test",
                "title": "Text Quality Paper",
                "pdf_path": str(pdf_path),
                "identity_contract": {
                    "artifact_type": "canonical_identity",
                    "schema_version": 2,
                    "paper_id": "paper:test",
                    "identity_verdict": "accepted",
                    "work_level_identity": {"title": "Text Quality Paper"},
                },
            }
        ),
        encoding="utf-8",
    )
    result = subprocess.run(
        [
            sys.executable,
            str(EXTRACT_SOURCE_SCRIPT),
            "--input",
            str(input_path),
            "--output",
            str(output_path),
        ],
        capture_output=True,
        text=True,
    )
    return result, json.loads(output_path.read_text(encoding="utf-8"))


def test_garbled_text_layer_blocks_source_extraction(tmp_path: Path) -> None:
    pdf_path = tmp_path / "garbled.pdf"
    write_text_pdf(pdf_path, [GARBLED_LINE] * 30)

    result, manifest = run_extraction(tmp_path, pdf_path)

    assert result.returncode == 2
    assert manifest["status"] == "blocked"
    assert manifest["blocked_code"] == "unreadable_text"
    assert "OCR" in result.stderr


def test_readable_text_passes_the_text_quality_check(tmp_path: Path) -> None:
    pdf_path = tmp_path / "readable.pdf"
    write_text_pdf(pdf_path, ["The model reads a paper and writes a careful note."] * 30)

    result, manifest = run_extraction(tmp_path, pdf_path)

    assert result.returncode == 0
    assert manifest["status"] == "ok"
    assert manifest["text_quality"]["status"] == "readable"


def test_cjk_text_passes_the_text_quality_check(tmp_path: Path) -> None:
    pdf_path = tmp_path / "cjk.pdf"
    lines = ["本文研究论文精读笔记的生成方法与质量评价。"] * 30
    write_text_pdf(pdf_path, lines, fontname="china-s")

    result, manifest = run_extraction(tmp_path, pdf_path)

    assert result.returncode == 0
    assert manifest["text_quality"]["status"] == "readable"


@pytest.mark.parametrize("max_pages", [None, 2])
def test_extract_source_text_opens_pdf_once_and_persists_full_doc_anchors(
    tmp_path: Path, monkeypatch, max_pages: int | None
) -> None:
    if fitz is None:
        pytest.skip("PyMuPDF is required for single-open tests.")
    pdf_path = tmp_path / "paper.pdf"
    write_test_pdf(
        pdf_path,
        [
            "Abstract\nThis paper validates single-open PDF source extraction.",
            "Method\nFigure 1: Main model architecture overview.",
            "References\n[1] Reference entry.",
            "Appendix\nA. Extra Experiments\nTable A1. Appendix ablation numbers.",
            "Figure 9: Late appendix qualitative result.",
        ],
    )
    fetch_path = tmp_path / "fetch.json"
    manifest_path = tmp_path / "paper_source_manifest.json"
    fetch_path.write_text(
        json.dumps(
            {
                "status": "ok",
                "script": "fetch_pdf.py",
                "paper_id": "paper:single-open",
                "title": "Single Open Paper",
                "pdf_path": str(pdf_path),
                "identity_contract": {
                    "artifact_type": "canonical_identity",
                    "schema_version": 2,
                    "paper_id": "paper:single-open",
                    "identity_verdict": "accepted",
                    "work_level_identity": {"title": "Single Open Paper"},
                },
            }
        ),
        encoding="utf-8",
    )

    open_count = 0
    real_open = fitz.open

    def counting_open(*args, **kwargs):
        nonlocal open_count
        open_count += 1
        return real_open(*args, **kwargs)

    monkeypatch.setattr(extract_source_text.fitz, "open", counting_open)
    argv = [
        "extract_source_text.py",
        "--input",
        str(fetch_path),
        "--output",
        str(manifest_path),
    ]
    if max_pages is not None:
        argv.extend(["--max-pages", str(max_pages)])
    monkeypatch.setattr(sys, "argv", argv)

    extract_source_text.main()

    assert open_count == 1
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["coverage"]["total_pages"] == 5
    assert manifest["coverage"]["appendix_detected"] is True
    assert manifest["coverage"]["appendix_start_page"] == 4
    assert manifest["appendix_index"]["sections"][0]["title"] == "A. Extra Experiments"
    assert manifest["caption_anchors"]["schema_version"] == 1
    assert set(manifest["caption_anchors"]["by_page"]) == {"2", "4", "5"}
