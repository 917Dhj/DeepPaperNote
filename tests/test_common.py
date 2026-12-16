from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

import _identity
import _metadata_sources
import common
from _note_paths import (
    existing_domain_dirs,
    resolve_note_output_mode,
    resolve_obsidian_note_path,
)
from _evidence_heuristics import (
    extract_mechanism_flow_sentences,
    extract_negative_claims,
    infer_paper_type,
)
from _metadata_sources import (
    fetch_arxiv_entries,
    enrich_metadata,
    resolve_reference,
    semantic_scholar_headers,
)
from _local_pdf_title import (
    extract_local_pdf_hints,
    choose_local_pdf_corrected_title,
)
from _identity import (
    clean_local_pdf_stem,
    extract_arxiv_id,
    extract_doi,
    infer_source_type,
)
from _pdf_text import (
    extract_appendix_index,
    extract_caption_lines,
    extract_pdf_sections,
    match_section_heading,
    normalize_caption_label,
    normalize_pdf_text_artifacts,
    pdf_coverage_summary,
)
from common import env_config_value


PROJECT_ROOT = Path(__file__).resolve().parents[1]
ENV_SCRIPT = PROJECT_ROOT / "skills" / "deeppapernote" / "scripts" / "check_environment.py"


class FakePdfPage:
    def __init__(self, text: str) -> None:
        self.text = text

    def get_text(self, mode: str) -> str:
        assert mode == "text"
        return self.text


class FakePdfDoc:
    def __init__(self, metadata: dict[str, str], pages: list[str]) -> None:
        self.metadata = metadata
        self._pages = [FakePdfPage(text) for text in pages]

    def __len__(self) -> int:
        return len(self._pages)

    def __getitem__(self, index: int) -> FakePdfPage:
        return self._pages[index]

    def close(self) -> None:
        return None


class FakeFitz:
    def __init__(self, doc: FakePdfDoc) -> None:
        self.doc = doc

    def open(self, path: Path) -> FakePdfDoc:
        return self.doc


def test_extract_doi_from_url_like_text() -> None:
    text = "Published version: https://doi.org/10.1038/s44184-025-00175-1."
    assert extract_doi(text) == "10.1038/s44184-025-00175-1"


def test_json_input_sha256_fingerprints_exact_file_bytes(tmp_path: Path) -> None:
    path = tmp_path / "plan.json"
    content = b'\xef\xbb\xbf{\r\n  "title": "Paper"\r\n}\r\n'
    path.write_bytes(content)

    assert common.json_input_sha256(path) == hashlib.sha256(content).hexdigest()
    assert common.json_input_sha256(tmp_path / "missing.json") == ""


def test_json_input_sha256_preserves_exact_long_inline_json() -> None:
    value = '  {"text": "' + "evidence " * 100 + '"}\n'

    assert common.json_input_sha256(value) == hashlib.sha256(value.encode()).hexdigest()
    assert common.maybe_load_json_record(value) == {"text": "evidence " * 100}


def test_extract_arxiv_id_strips_version() -> None:
    text = "https://arxiv.org/abs/2508.09736v4"
    assert extract_arxiv_id(text) == "2508.09736"


def test_extract_arxiv_id_does_not_match_plain_doi_suffix() -> None:
    text = "doi: 10.3389/fpubh.2019.00399"
    assert extract_arxiv_id(text) is None


def test_extract_arxiv_id_supports_arxiv_doi_marker() -> None:
    text = "doi: 10.48550/arXiv.2302.13971"
    assert extract_arxiv_id(text) == "2302.13971"


def test_infer_source_type_prefers_doi_over_arxiv_like_suffix() -> None:
    assert infer_source_type("10.3389/fpubh.2019.00399") == "doi"


def test_infer_source_type_for_local_pdf(tmp_path: Path) -> None:
    pdf_path = tmp_path / "paper.pdf"
    pdf_path.write_bytes(b"%PDF-1.4")
    assert infer_source_type(str(pdf_path)) == "local_pdf"


def test_clean_local_pdf_stem_removes_zotero_style_noise() -> None:
    stem = "Xu 等 - 2025 - Identifying psychiatric manifestations in outpatients with depression and anxiety a large language-182952"
    assert clean_local_pdf_stem(stem) == "Identifying psychiatric manifestations in outpatients with depression and anxiety a large language"


def test_normalize_pdf_text_artifacts_expands_ligatures() -> None:
    assert normalize_pdf_text_artifacts("Efﬁcient ﬂow oﬀers aﬃne aﬄuent") == "Efficient flow offers affine affluent"


def test_match_section_heading_supports_chinese_and_nonstandard_english_headings() -> None:
    assert match_section_heading("一、摘要") == "abstract"
    assert match_section_heading("2 材料与方法") == "method"
    assert match_section_heading("3. 实验结果") == "experiment"
    assert match_section_heading("4 结论") == "conclusion"
    assert match_section_heading("参考文献") == "stop"
    assert match_section_heading("Findings") == "experiment"
    assert match_section_heading("Materials and Methods") == "method"
    assert match_section_heading("Study Design") == "method"
    assert match_section_heading("Data") == "data"


def test_extract_caption_lines_supports_chinese_figure_and_table_labels() -> None:
    text = "\n".join(
        [
            "图 1：总体框架。",
            "图2 | 消融实验流程",
            "表 1 实验结果",
            "Table 2. English baseline",
        ]
    )

    figure_captions = extract_caption_lines(text, "figure")
    table_captions = extract_caption_lines(text, "table")

    assert figure_captions[:2] == [
        {"id": "图 1", "caption": "总体框架。"},
        {"id": "图 2", "caption": "消融实验流程"},
    ]
    assert table_captions[:2] == [
        {"id": "表 1", "caption": "实验结果"},
        {"id": "Table 2", "caption": "English baseline"},
    ]


def test_extract_caption_lines_supports_conservative_appendix_labels() -> None:
    text = "\n".join(
        [
            "Fig. S1. Supplemental ablation.",
            "Figure A2: Appendix pipeline.",
            "Table S3 Extended results.",
        ]
    )

    assert extract_caption_lines(text, "figure") == [
        {"id": "Fig S1", "caption": "Supplemental ablation."},
        {"id": "Figure A2", "caption": "Appendix pipeline."},
    ]
    assert extract_caption_lines(text, "table") == [
        {"id": "Table S3", "caption": "Extended results."},
    ]


def test_extract_caption_lines_supports_extended_scheme_algorithm_labels() -> None:
    text = "\n".join(
        [
            "Extended Data Fig. 1. Extra examples.",
            "Extended Data Figure 2: Extra overview.",
            "Extended Data Table 1. Extra results.",
            "Scheme 2. Synthetic route.",
            "Algorithm 1 Training loop.",
        ]
    )

    assert extract_caption_lines(text, "figure") == [
        {"id": "Extended Data Fig 1", "caption": "Extra examples."},
        {"id": "Extended Data Fig 2", "caption": "Extra overview."},
        {"id": "Scheme 2", "caption": "Synthetic route."},
        {"id": "Algorithm 1", "caption": "Training loop."},
    ]
    assert extract_caption_lines(text, "table") == [
        {"id": "Extended Data Table 1", "caption": "Extra results."},
    ]


def test_normalize_caption_label_supports_extended_scheme_algorithm_labels() -> None:
    assert normalize_caption_label("Extended Data Fig. 1") == "Extended Data Fig 1"
    assert normalize_caption_label("Extended Data Figure 1") == "Extended Data Fig 1"
    assert normalize_caption_label("Extended Data Table 1") == "Extended Data Table 1"
    assert normalize_caption_label("Scheme 2") == "Scheme 2"
    assert normalize_caption_label("Algorithm 1") == "Algorithm 1"


def test_extract_caption_lines_rejects_caption_like_prose() -> None:
    text = "\n".join(
        [
            "Figure out whether the method generalizes before drawing conclusions.",
            "Table stakes for a good benchmark include held-out evaluation.",
            "Figuratively speaking, the result is not a Figure caption.",
            "Figure 2.1. Hierarchical result.",
            "Figure 3(a). Subpanel detail.",
        ]
    )

    assert extract_caption_lines(text, "figure") == []
    assert extract_caption_lines(text, "table") == []


def test_extract_pdf_sections_supports_chinese_headings(tmp_path: Path, monkeypatch) -> None:
    pdf_path = tmp_path / "paper.pdf"
    pdf_path.write_bytes(b"%PDF-1.4")
    fake_doc = FakePdfDoc(
        metadata={},
        pages=[
            "\n".join(
                [
                    "摘要",
                    "本文提出一个证据优先的阅读流程。",
                    "1 引言",
                    "现有方法容易过度总结。",
                    "2 材料与方法",
                    "我们构建了一个分阶段处理管线。",
                    "3 实验结果",
                    "该方法在三个数据集上提升明显。",
                    "参考文献",
                    "[1] Ignored reference.",
                ]
            )
        ],
    )
    monkeypatch.setattr("_pdf_text.fitz", FakeFitz(fake_doc))

    sections = extract_pdf_sections(pdf_path)

    assert sections["abstract"] == "本文提出一个证据优先的阅读流程。"
    assert sections["introduction"] == "现有方法容易过度总结。"
    assert sections["method"] == "我们构建了一个分阶段处理管线。"
    assert sections["experiment"] == "该方法在三个数据集上提升明显。"
    assert "conclusion" not in sections


def test_pdf_coverage_reports_page_limit_and_late_appendix(tmp_path: Path, monkeypatch) -> None:
    pdf_path = tmp_path / "paper.pdf"
    pdf_path.write_bytes(b"%PDF-1.4")
    pages = [f"Page {index}" for index in range(1, 26)]
    pages[9] = "References\n[1] Ignored reference."
    pages[19] = "Appendix\nAdditional experiments."
    fake_doc = FakePdfDoc(metadata={}, pages=pages)
    monkeypatch.setattr("_pdf_text.fitz", FakeFitz(fake_doc))

    coverage = pdf_coverage_summary(pdf_path, max_pages=18)

    assert coverage["total_pages"] == 25
    assert coverage["text_max_pages"] == 18
    assert coverage["text_pages_scanned"] == 18
    assert coverage["truncated_due_to_page_limit"] is True
    assert coverage["references_start_page"] == 10
    assert coverage["appendix_detected"] is True
    assert coverage["appendix_start_page"] == 20
    assert coverage["section_stop_reason"] == "references"
    assert coverage["section_stop_page"] == 10


def test_extract_appendix_index_reports_sections_and_captions(tmp_path: Path, monkeypatch) -> None:
    pdf_path = tmp_path / "paper.pdf"
    pdf_path.write_bytes(b"%PDF-1.4")
    pages = [f"Page {index}" for index in range(1, 20)]
    pages.append(
        "\n".join(
            [
                "Appendix",
                "A. Additional Experiments",
                "Table A1. Extra ablation results",
                "B. Hyperparameters",
                "Figure A1: Qualitative examples",
            ]
        )
    )
    pages.extend(f"Appendix tail page {index}" for index in range(21, 26))
    fake_doc = FakePdfDoc(metadata={}, pages=pages)
    monkeypatch.setattr("_pdf_text.fitz", FakeFitz(fake_doc))

    coverage = pdf_coverage_summary(pdf_path, max_pages=18)
    index = extract_appendix_index(pdf_path, coverage)

    assert index["appendix_detected"] is True
    assert index["start_page"] == 20
    assert index["sections"][:2] == [
        {"title": "A. Additional Experiments", "page": 20},
        {"title": "B. Hyperparameters", "page": 20},
    ]
    assert index["table_captions"][:1] == [
        {"id": "Table A1", "caption": "Extra ablation results", "page_hint": "p.20"}
    ]
    assert index["figure_captions"][:1] == [
        {"id": "Figure A1", "caption": "Qualitative examples", "page_hint": "p.20"}
    ]


def test_extract_local_pdf_hints_prefers_pdf_metadata_title_and_doi(tmp_path: Path, monkeypatch) -> None:
    pdf_path = tmp_path / "paper.pdf"
    pdf_path.write_bytes(b"%PDF-1.4")
    fake_doc = FakePdfDoc(
        metadata={
            "title": "Identifying psychiatric manifestations in outpatients with depression and anxiety: a large language model-based approach",
            "subject": "npj Mental Health Research, doi:10.1038/s44184-025-00175-1",
        },
        pages=["Ignored fallback title"],
    )
    monkeypatch.setattr("_local_pdf_title.fitz", FakeFitz(fake_doc))

    hints = extract_local_pdf_hints(pdf_path)

    assert hints["title"] == "Identifying psychiatric manifestations in outpatients with depression and anxiety: a large language model-based approach"
    assert hints["doi"] == "10.1038/s44184-025-00175-1"


def test_extract_local_pdf_hints_falls_back_to_first_page_title(tmp_path: Path, monkeypatch) -> None:
    pdf_path = tmp_path / "paper.pdf"
    pdf_path.write_bytes(b"%PDF-1.4")
    fake_doc = FakePdfDoc(
        metadata={},
        pages=[
            "\n".join(
                [
                    "npj | mental health research Article",
                    "https://doi.org/10.1038/s44184-025-00175-1",
                    "LLaMA: Open and Efﬁcient Foundation Language Models",
                    "Hugo Touvron, Thibaut Lavril",
                ]
            )
        ],
    )
    monkeypatch.setattr("_local_pdf_title.fitz", FakeFitz(fake_doc))

    hints = extract_local_pdf_hints(pdf_path)

    assert hints["title"] == "LLaMA: Open and Efficient Foundation Language Models"
    assert hints["doi"] == "10.1038/s44184-025-00175-1"


@pytest.mark.parametrize(
    ("header", "title"),
    [
        ("", "Segment Anything"),
        ("Research Article", "Segment Anything"),
        ("Original Article", "Segment Anything"),
        ("Review Article", "Segment Anything"),
        ("RESEARCH ARTICLE", "Segment Anything"),
        ("", "Research Article Segmentation With Prompted Masks"),
    ],
)
def test_extract_local_pdf_hints_prefers_concise_first_page_title(
    tmp_path: Path, monkeypatch, header: str, title: str,
) -> None:
    pdf_path = tmp_path / "paper.pdf"
    pdf_path.write_bytes(b"%PDF-1.4")
    fake_doc = FakePdfDoc(
        metadata={},
        pages=[
            "\n".join(
                [
                    header,
                    title,
                    "Alexander Kirillov, Eric Mintun",
                    "Meta AI Research, FAIR",
                ]
            )
        ],
    )
    monkeypatch.setattr("_local_pdf_title.fitz", FakeFitz(fake_doc))

    hints = extract_local_pdf_hints(pdf_path)

    assert hints["title"] == title


def test_resolve_reference_local_pdf_uses_extracted_hints(tmp_path: Path, monkeypatch) -> None:
    pdf_path = tmp_path / "paper.pdf"
    pdf_path.write_bytes(b"%PDF-1.4")
    monkeypatch.setattr(
        "_metadata_sources.extract_local_pdf_hints",
        lambda path: {
            "title": "LLaMA: Open and Efficient Foundation Language Models",
            "doi": "10.48550/arXiv.2302.13971",
            "arxiv_id": "2302.13971",
        },
    )

    resolved = resolve_reference(str(pdf_path))

    assert resolved["source_type"] == "local_pdf"
    assert resolved["title"] == "LLaMA: Open and Efficient Foundation Language Models"
    assert resolved["doi"] == "10.48550/arXiv.2302.13971"
    assert resolved["arxiv_id"] == "2302.13971"


def test_local_pdf_low_confidence_title_uses_external_identity_match() -> None:
    corrected = choose_local_pdf_corrected_title(
        {
            "title": "Provided proper attribution is provided, Google hereby grants permission to",
            "local_pdf_title_source": "first_page_title_used",
            "arxiv_id": "1706.03762",
            "doi": "10.48550/arXiv.1706.03762",
        },
        [
            {
                "title": "Attention Is All You Need",
                "arxiv_id": "1706.03762",
                "doi": "10.48550/arXiv.1706.03762",
                "metadata_sources": ["arxiv"],
            }
        ],
    )

    assert corrected == "Attention Is All You Need"


def test_local_pdf_good_title_does_not_use_unrelated_external_title() -> None:
    corrected = choose_local_pdf_corrected_title(
        {
            "title": "A Careful Local PDF Title",
            "local_pdf_title_source": "first_page_title_used",
            "arxiv_id": "1706.03762",
        },
        [
            {
                "title": "Attention Is All You Need",
                "arxiv_id": "1706.03762",
                "metadata_sources": ["arxiv"],
            }
        ],
    )

    assert corrected == ""


def test_manifestation_equivalence_accepts_identical_cjk_identity() -> None:
    title = "双元联盟网络如何影响突破式创新——技术能力与网络惯例的调节作用"
    decision = _identity.manifestation_equivalence_decision(
        {"title": title, "authors": ["朱云鹃"]},
        {"title": title, "authors": ["朱云鹃"]},
    )

    evidence = {item["kind"]: item for item in decision["evidence"]}
    assert decision["status"] == "equivalent"
    assert evidence["title_similarity"]["score"] == 1.0
    assert evidence["leading_author"]["status"] == "match"


def test_manifestation_equivalence_rejects_distinct_spaced_cjk_authors() -> None:
    decision = _identity.manifestation_equivalence_decision(
        {"title": "完全不同论文", "authors": ["李 云鹃"]},
        {"title": "深度学习研究一", "authors": ["朱 云鹃"]},
    )

    evidence = {item["kind"]: item for item in decision["evidence"]}
    assert decision["status"] == "ambiguous"
    assert evidence["leading_author"]["status"] == "conflict"


def test_manifestation_equivalence_preserves_unicode_combining_marks() -> None:
    decision = _identity.manifestation_equivalence_decision(
        {"title": "कतब", "authors": ["करण"]},
        {"title": "किताब", "authors": ["किरण"]},
    )

    evidence = {item["kind"]: item for item in decision["evidence"]}
    assert decision["status"] == "ambiguous"
    assert evidence["title_similarity"]["score"] == 0.0
    assert evidence["leading_author"]["status"] == "conflict"


def test_ascii_identity_matching_remains_unchanged() -> None:
    assert common.normalize_title("Attention: Is All You Need!") == (
        "attention is all you need"
    )
    equivalent = _identity.manifestation_equivalence_decision(
        {"title": "attention is all you need", "authors": ["Alice Example"]},
        {"title": "Attention Is All You Need", "authors": ["Alice Example"]},
    )
    ambiguous = _identity.manifestation_equivalence_decision(
        {"title": "Completely Different Paper", "authors": ["Bob Other"]},
        {"title": "Attention Is All You Need", "authors": ["Alice Example"]},
    )

    assert equivalent["status"] == "equivalent"
    assert ambiguous["status"] == "ambiguous"


def test_identity_adjudication_accepts_identical_cjk_author() -> None:
    title = "双元联盟网络如何影响突破式创新——技术能力与网络惯例的调节作用"
    decision = _identity.adjudicate_identity_observations(
        {"title": title, "authors": ["朱云鹃"], "year": "2026"},
        [
            {
                "provider": "crossref",
                "record": {
                    "title": title,
                    "authors": ["朱云鹃"],
                    "year": "2026",
                },
            }
        ],
    )

    assert decision["rejected_observations"] == []
    assert len(decision["accepted_observations"]) == 1
    assert decision["accepted_observations"][0]["reason"] == "title_author_year"


def test_resolve_note_output_mode_falls_back_to_workspace(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    config = {
        "obsidian_vault": "",
        "workspace_output_dir": "DeepPaperNote_output",
    }
    mode, root = resolve_note_output_mode(config)
    assert mode == "workspace"
    assert root == tmp_path / "DeepPaperNote_output"


@pytest.mark.parametrize(
    "workspace_output_dir", ["../outside", "/outside", r"\outside", r"C:\outside"]
)
def test_resolve_note_output_mode_rejects_workspace_root_outside_save_target(
    tmp_path: Path,
    monkeypatch,
    workspace_output_dir: str,
) -> None:
    monkeypatch.chdir(tmp_path)
    config = {
        "obsidian_vault": "",
        "workspace_output_dir": workspace_output_dir,
    }

    with pytest.raises(RuntimeError, match="workspace_output_dir"):
        resolve_note_output_mode(config)


def test_runtime_config_ignores_read_arxiv_obsidian_vault(tmp_path: Path, monkeypatch) -> None:
    legacy_vault = tmp_path / "legacy_vault"
    legacy_vault.mkdir()
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("DEEPPAPERNOTE_OBSIDIAN_VAULT", raising=False)
    monkeypatch.setenv("READ_ARXIV_OBSIDIAN_VAULT", str(legacy_vault))
    monkeypatch.setenv("DEEPPAPERNOTE_DISABLE_SHELL_CONFIG", "1")

    config = common.runtime_config()
    mode, root = resolve_note_output_mode(config)

    assert config["obsidian_vault"] == ""
    assert mode == "workspace"
    assert root == tmp_path / "DeepPaperNote_output"


def test_runtime_config_accepts_complete_environment_without_user_configuration(
    tmp_path: Path, monkeypatch
) -> None:
    config_path = tmp_path / "missing" / "config.json"
    monkeypatch.setenv("DEEPPAPERNOTE_CONFIG_PATH", str(config_path))
    monkeypatch.setenv("DEEPPAPERNOTE_OUTPUT_LANGUAGE", "en")
    monkeypatch.setenv("DEEPPAPERNOTE_SAVE_MODE", "workspace")

    config = common.runtime_config()

    assert config["output_language"] == "en"
    assert config["save_mode"] == "workspace"
    assert not config_path.exists()


def test_runtime_config_fills_partial_environment_from_user_configuration(
    monkeypatch,
) -> None:
    monkeypatch.setenv("DEEPPAPERNOTE_OUTPUT_LANGUAGE", "en")

    config = common.runtime_config()

    assert config["output_language"] == "en"
    assert config["save_mode"] == "workspace"


def test_runtime_config_uses_complete_obsidian_environment_without_reading_invalid_file(
    tmp_path: Path, monkeypatch
) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    config_path = tmp_path / "config.json"
    config_path.write_text("{broken", encoding="utf-8")
    monkeypatch.setenv("DEEPPAPERNOTE_CONFIG_PATH", str(config_path))
    monkeypatch.setenv("DEEPPAPERNOTE_OUTPUT_LANGUAGE", "zh-CN")
    monkeypatch.setenv("DEEPPAPERNOTE_SAVE_MODE", "obsidian")
    monkeypatch.setenv("DEEPPAPERNOTE_OBSIDIAN_VAULT", str(vault))
    monkeypatch.setenv("DEEPPAPERNOTE_PAPERS_DIR", "Research/Papers")

    config = common.runtime_config()

    assert config["obsidian_vault"] == str(vault)
    assert config["papers_dir"] == "Research/Papers"
    assert config_path.read_text(encoding="utf-8") == "{broken"


def test_resolve_obsidian_note_path_in_workspace_mode(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    config = {
        "obsidian_vault": "",
        "workspace_output_dir": "DeepPaperNote_output",
        "papers_dir": "Research/Papers",
    }
    path = resolve_obsidian_note_path(config, title="My Test Paper")
    assert path == tmp_path / "DeepPaperNote_output" / "My_Test_Paper" / "My_Test_Paper.md"


def test_resolve_obsidian_note_path_in_vault_mode(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    config = {
        "obsidian_vault": str(vault),
        "papers_dir": "Research/Papers",
        "workspace_output_dir": "DeepPaperNote_output",
    }
    path = resolve_obsidian_note_path(config, title="My Test Paper", subdir="心理健康")
    assert path == vault / "Research/Papers" / "心理健康" / "My_Test_Paper" / "My_Test_Paper.md"


@pytest.mark.parametrize(
    ("config_override", "path_args", "field"),
    [
        ({"papers_dir": "../outside"}, {}, "papers_dir"),
        ({"papers_dir": "/outside"}, {}, "papers_dir"),
        ({}, {"subdir": "../outside"}, "subdir"),
        ({}, {"subdir": "/outside"}, "subdir"),
        ({}, {"filename": "/outside.md"}, "filename"),
        ({}, {"filename": r"C:\outside.md"}, "filename"),
    ],
)
def test_resolve_obsidian_note_path_rejects_paths_outside_save_target(
    tmp_path: Path,
    config_override: dict[str, str],
    path_args: dict[str, str],
    field: str,
) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    config = {
        "obsidian_vault": str(vault),
        "papers_dir": "Research/Papers",
        "workspace_output_dir": "DeepPaperNote_output",
        **config_override,
    }

    with pytest.raises(RuntimeError, match=field):
        resolve_obsidian_note_path(config, title="Paper", **path_args)


def test_resolve_obsidian_note_path_allows_nested_filename_inside_save_target(
    tmp_path: Path,
) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    config = {
        "obsidian_vault": str(vault),
        "papers_dir": "Research/Papers",
        "workspace_output_dir": "DeepPaperNote_output",
    }

    path = resolve_obsidian_note_path(
        config,
        title="Paper",
        subdir="Benchmark",
        filename="nested/Paper.md",
    )

    assert path == vault / "Research/Papers/Benchmark/Paper/nested/Paper.md"


def test_existing_domain_dirs_excludes_root_level_paper_folder(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    papers = vault / "Research" / "Papers"
    (papers / "大模型").mkdir(parents=True)
    paper_dir = papers / "Attention_Is_All_You_Need"
    paper_dir.mkdir(parents=True)
    (paper_dir / "Attention_Is_All_You_Need.zh-CN.md").write_text(
        "# note\n",
        encoding="utf-8",
    )

    config = {
        "obsidian_vault": str(vault),
        "papers_dir": "Research/Papers",
        "workspace_output_dir": "DeepPaperNote_output",
    }
    assert existing_domain_dirs(config) == ["大模型"]


@pytest.mark.parametrize(
    ("title", "abstract", "expected"),
    [
        (
            "Sparse Transformers for Long Context Modeling",
            "We propose a new attention mechanism and evaluate ablations.",
            "method",
        ),
        (
            "A Benchmark for Multimodal Reasoning",
            "The paper introduces a dataset, leaderboard, and evaluation suite.",
            "benchmark_or_dataset",
        ),
        (
            "Patient Anxiety Screening with Mobile Signals",
            "A clinical patient study measures depression and anxiety symptoms.",
            "human_subjects_empirical",
        ),
        (
            "Digital Labor and Platform Governance",
            "This paper develops a theoretical framing for a social science corpus.",
            "humanities_argument",
        ),
        (
            "Position: Benchmarks Should Report Contamination",
            "We argue that evaluation reports must include contamination checks.",
            "position",
        ),
        (
            "How Counselors Use Chatbots",
            "Semi-structured interviews with 20 counselors were analysed with thematic analysis.",
            "qualitative_empirical",
        ),
        (
            "A Systematic Review of Retrieval-Augmented Generation",
            "We synthesize literature review evidence and summarize open problems.",
            "survey_or_review",
        ),
        (
            "A Review-Aware Optimizer for Neural Networks",
            "We propose a training method with ablation studies.",
            "method",
        ),
        (
            "A Review of Optimizer Stability",
            "We propose a training method with ablation studies.",
            "method",
        ),
    ],
)
def test_infer_paper_type_distinguishes_supported_types(title: str, abstract: str, expected: str) -> None:
    paper_type, _ = infer_paper_type(title, abstract)

    assert paper_type == expected


def test_env_config_value_falls_back_to_shell_file(tmp_path: Path, monkeypatch) -> None:
    shell_file = tmp_path / ".zshenv"
    shell_file.write_text(
        '\n# comment\nexport DEEPPAPERNOTE_SEMANTIC_SCHOLAR_API_KEY="redacted"\n',
        encoding="utf-8",
    )
    monkeypatch.delenv("DEEPPAPERNOTE_SEMANTIC_SCHOLAR_API_KEY", raising=False)
    monkeypatch.delenv("SEMANTIC_SCHOLAR_API_KEY", raising=False)
    monkeypatch.setattr("common.SHELL_CONFIG_FILES", [shell_file])

    assert env_config_value("DEEPPAPERNOTE_SEMANTIC_SCHOLAR_API_KEY") == "redacted"
    assert semantic_scholar_headers()["x-api-key"] == "redacted"


def test_check_environment_reports_semantic_scholar_key_from_env(tmp_path: Path) -> None:
    env = os.environ.copy()
    env["DEEPPAPERNOTE_SEMANTIC_SCHOLAR_API_KEY"] = "env_key"

    result = subprocess.run(
        [sys.executable, str(ENV_SCRIPT)],
        cwd=tmp_path,
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )
    payload = json.loads(result.stdout)
    assert payload["python"]["executable"]
    assert payload["python"]["version"]
    assert isinstance(payload["python"]["fitz_installed"], bool)
    assert isinstance(payload["python"]["pytesseract_installed"], bool)
    assert isinstance(payload["python"]["pillow_installed"], bool)
    assert payload["metadata"]["semantic_scholar_api_key_configured"] is True


def test_extract_negative_claims_detects_unstable_ablation_sentence() -> None:
    text = (
        "Without the retrieval module, F1 drops by 3.2 points and training becomes unstable after 10k steps. "
        "Our full model improves AUROC by 1.1 points."
    )
    claims = extract_negative_claims(text)
    assert len(claims) == 1
    assert "drops by 3.2 points" in claims[0]


def test_extract_negative_claims_ignores_positive_without_sentence() -> None:
    text = "Without extra fine-tuning, the model still outperforms the strongest baseline by 2.0 points."
    claims = extract_negative_claims(text)
    assert claims == []


def test_extract_mechanism_flow_sentences_prefers_action_chain_language() -> None:
    text = (
        "The visual encoder extracts frame-level features and sends them to the projection layer. "
        "The fusion module concatenates audio tokens with visual tokens and compresses them into shared representations. "
        "The decoder then generates the final response."
    )
    claims = extract_mechanism_flow_sentences(text)
    assert len(claims) == 3
    assert "extracts frame-level features" in claims[0]


def test_fetch_arxiv_entries_returns_empty_on_http_error(monkeypatch) -> None:
    def raising_http_get_text(*args: object, **kwargs: object) -> str:
        raise RuntimeError("network down")

    monkeypatch.setattr("_metadata_sources.http_get_text", raising_http_get_text)

    assert fetch_arxiv_entries(search_query='ti:"test"', max_results=1) == []


def test_fetch_arxiv_entries_returns_empty_on_invalid_xml(monkeypatch) -> None:
    monkeypatch.setattr("_metadata_sources.http_get_text", lambda *args, **kwargs: "<not-xml")

    assert fetch_arxiv_entries(search_query='ti:"test"', max_results=1) == []


def test_resolve_reference_title_defers_provider_selection(monkeypatch) -> None:
    semantic_match = {
        "title": "Example Paper",
        "authors": ["Alice Example"],
        "abstract": "Strong abstract",
        "venue": "ExampleConf",
        "year": "2025",
        "metadata_sources": ["semantic_scholar"],
    }
    monkeypatch.setattr(
        "_metadata_sources.search_semantic_scholar",
        lambda *args, **kwargs: [semantic_match],
    )
    monkeypatch.setattr("_metadata_sources.search_crossref_by_title", lambda *args, **kwargs: [])
    monkeypatch.setattr("_metadata_sources.search_openalex_by_title", lambda *args, **kwargs: [])
    monkeypatch.setattr("_metadata_sources.fetch_arxiv_entries", lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("arxiv down")))

    resolved = resolve_reference("Example Paper")

    assert resolved["status"] == "ok"
    assert resolved["title"] == "Example Paper"
    assert resolved["metadata_sources"] == ["title_query"]
    assert resolved["identity_confidence"] == "low"
    assert "title_query_unmatched" in resolved["identity_confidence_reasons"]


def test_resolve_reference_doi_sets_high_identity_confidence(monkeypatch) -> None:
    monkeypatch.setattr("_metadata_sources.fetch_crossref_by_doi", lambda *args, **kwargs: None)

    resolved = resolve_reference("10.1000/example")

    assert resolved["identity_confidence"] == "high"
    assert "doi_present" in resolved["identity_confidence_reasons"]


def test_resolve_reference_arxiv_id_sets_high_identity_confidence(monkeypatch) -> None:
    monkeypatch.setattr(
        "_metadata_sources.safe_fetch_arxiv_entries",
        lambda *args, **kwargs: [
            {
                "title": "Arxiv Paper",
                "arxiv_id": "2501.00001",
                "metadata_sources": ["arxiv"],
            }
        ],
    )

    resolved = resolve_reference("2501.00001")

    assert resolved["identity_confidence"] == "high"
    assert "arxiv_id_present" in resolved["identity_confidence_reasons"]


def test_resolve_reference_zotero_key_sets_high_identity_confidence() -> None:
    resolved = resolve_reference("ABCDEFGH")

    assert resolved["identity_confidence"] == "high"
    assert "zotero_key_present" in resolved["identity_confidence_reasons"]


def test_resolve_reference_local_pdf_with_extracted_doi_sets_high_identity_confidence(
    tmp_path: Path,
    monkeypatch,
) -> None:
    pdf_path = tmp_path / "paper.pdf"
    pdf_path.write_bytes(b"%PDF-1.4")
    fake_doc = FakePdfDoc(
        metadata={},
        pages=["A Strong Enough Paper Title For Testing\nhttps://doi.org/10.1234/test"],
    )
    monkeypatch.setattr("_local_pdf_title.fitz", FakeFitz(fake_doc))

    resolved = resolve_reference(str(pdf_path))

    assert resolved["identity_confidence"] == "high"
    assert "doi_present" in resolved["identity_confidence_reasons"]
    assert "first_page_title_used" in resolved["identity_confidence_reasons"]


def test_resolve_reference_local_pdf_artifact_stem_sets_low_identity_confidence(
    tmp_path: Path,
    monkeypatch,
) -> None:
    pdf_path = tmp_path / "Touvron 等 - 2023 - LLaMA Open and Efficient Foundation Language Models-824666.pdf"
    pdf_path.write_bytes(b"%PDF-1.4")
    fake_doc = FakePdfDoc(metadata={}, pages=["Abstract\nshort"])
    monkeypatch.setattr("_local_pdf_title.fitz", FakeFitz(fake_doc))

    resolved = resolve_reference(str(pdf_path))

    assert resolved["identity_confidence"] == "low"
    assert "local_pdf_artifact_title" in resolved["identity_confidence_reasons"]
    assert "local_pdf_stem_used" in resolved["identity_confidence_reasons"]


def test_enrich_metadata_rejects_unlinked_doi_when_arxiv_provider_fails(monkeypatch) -> None:
    semantic_match = {
        "title": "Example Paper",
        "authors": ["Alice Example", "Bob Example"],
        "abstract": "Strong abstract",
        "venue": "ExampleConf",
        "year": "2025",
        "doi": "10.1000/example",
        "metadata_sources": ["semantic_scholar"],
    }
    monkeypatch.setattr(
        "_metadata_sources.search_semantic_scholar",
        lambda *args, **kwargs: [semantic_match],
    )
    monkeypatch.setattr("_metadata_sources.search_crossref_by_title", lambda *args, **kwargs: [])
    monkeypatch.setattr("_metadata_sources.search_openalex_by_title", lambda *args, **kwargs: [])
    monkeypatch.setattr("_metadata_sources.fetch_arxiv_entries", lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("arxiv down")))

    enriched = enrich_metadata({"title": "Example Paper", "arxiv_id": "2501.00001", "metadata_sources": ["seed_record"]})

    assert enriched["title"] == "Example Paper"
    assert enriched["doi"] == "10.48550/arXiv.2501.00001"
    assert "venue" not in enriched
    assert "year" not in enriched
    assert "abstract" not in enriched


def test_normalize_openalex_keeps_landing_page_out_of_pdf_url() -> None:
    normalized = _metadata_sources.normalize_openalex_work(
        {
            "display_name": "The Effectiveness of Crisis Line Services: A Systematic Review",
            "ids": {"doi": "https://doi.org/10.3389/fpubh.2019.00399"},
            "primary_location": {
                "landing_page_url": "https://doi.org/10.3389/fpubh.2019.00399",
                "source": {"display_name": "Frontiers in Public Health"},
            },
            "best_oa_location": {
                "landing_page_url": "https://doi.org/10.3389/fpubh.2019.00399",
            },
            "publication_year": 2020,
        }
    )

    assert normalized["pdf_url"] == ""
    assert normalized["source_url"] == "https://doi.org/10.3389/fpubh.2019.00399"


def test_enrich_metadata_does_not_promote_filename_only_local_pdf(monkeypatch) -> None:
    semantic_match = {
        "title": "LLaMA: Open and Efficient Foundation Language Models",
        "authors": ["Hugo Touvron", "Thibaut Lavril"],
        "venue": "arXiv.org",
        "year": "2023",
        "doi": "10.48550/arXiv.2302.13971",
        "arxiv_id": "2302.13971",
        "metadata_sources": ["semantic_scholar"],
        "source": "semantic_scholar",
        "source_type": "semantic_scholar",
        "source_url": "https://www.semanticscholar.org/paper/llama",
    }
    monkeypatch.setattr(
        "_metadata_sources.search_semantic_scholar",
        lambda *args, **kwargs: [semantic_match],
    )
    monkeypatch.setattr("_metadata_sources.search_crossref_by_title", lambda *args, **kwargs: [])
    monkeypatch.setattr("_metadata_sources.search_openalex_by_title", lambda *args, **kwargs: [])
    monkeypatch.setattr("_metadata_sources.safe_fetch_arxiv_entries", lambda *args, **kwargs: [])

    enriched = enrich_metadata(
        {
            "source_type": "local_pdf",
            "title": "Touvron 等 - 2023 - LLaMA Open and Efficient Foundation Language Models-824666",
            "local_pdf_path": "/tmp/llama.pdf",
            "metadata_sources": ["local_pdf"],
        }
    )

    assert enriched["title"].startswith("Touvron 等 - 2023")
    assert "doi" not in enriched
    assert "arxiv_id" not in enriched
    assert enriched["metadata_sources"] == ["local_pdf"]


def test_enrich_metadata_keeps_low_confidence_without_independent_local_pdf_evidence(
    monkeypatch,
) -> None:
    semantic_match = {
        "title": "A Strong External Metadata Title For Testing",
        "authors": ["Alice Example"],
        "venue": "ExampleConf",
        "year": "2025",
        "metadata_sources": ["semantic_scholar"],
        "source": "semantic_scholar",
        "source_type": "semantic_scholar",
        "source_url": "https://www.semanticscholar.org/paper/example",
    }
    monkeypatch.setattr(
        "_metadata_sources.search_semantic_scholar",
        lambda *args, **kwargs: [semantic_match],
    )
    monkeypatch.setattr("_metadata_sources.search_crossref_by_title", lambda *args, **kwargs: [])
    monkeypatch.setattr("_metadata_sources.search_openalex_by_title", lambda *args, **kwargs: [])
    monkeypatch.setattr("_metadata_sources.safe_fetch_arxiv_entries", lambda *args, **kwargs: [])

    enriched = enrich_metadata(
        {
            "source_type": "local_pdf",
            "title": "Li 等 - 2025 - A Strong External Metadata Title For Testing-123456",
            "local_pdf_path": "/tmp/example.pdf",
            "metadata_sources": ["local_pdf"],
            "identity_confidence": "low",
            "identity_confidence_reasons": ["local_pdf_artifact_title", "local_pdf_stem_used"],
        }
    )

    assert enriched["title"].startswith("Li 等 - 2025")
    assert enriched["identity_confidence"] == "low"
    assert "local_pdf_artifact_title" in enriched["identity_confidence_reasons"]


def test_enrich_metadata_does_not_choose_published_doi_from_filename_only_match(
    monkeypatch,
) -> None:
    published = {
        "title": "Identifying psychiatric manifestations in outpatients with depression and anxiety: a large language model-based approach",
        "authors": ["Shihao Xu"],
        "venue": "npj Mental Health Research",
        "year": "2025",
        "doi": "10.1038/s44184-025-00175-1",
        "metadata_sources": ["crossref"],
        "source": "crossref",
        "source_type": "crossref",
        "source_url": "https://doi.org/10.1038/s44184-025-00175-1",
    }
    preprint = {
        "title": "Identifying Psychiatric Manifestations in Outpatients with Depression and Anxiety: A Large Language Model-Based Approach",
        "authors": ["Shihao Xu"],
        "venue": "",
        "year": "2025",
        "doi": "10.1101/2025.01.03.24318117",
        "metadata_sources": ["crossref"],
        "source": "crossref",
        "source_type": "crossref",
        "source_url": "https://doi.org/10.1101/2025.01.03.24318117",
    }
    monkeypatch.setattr("_metadata_sources.search_semantic_scholar", lambda *args, **kwargs: [])
    monkeypatch.setattr("_metadata_sources.search_openalex_by_title", lambda *args, **kwargs: [])
    monkeypatch.setattr("_metadata_sources.safe_fetch_arxiv_entries", lambda *args, **kwargs: [])
    monkeypatch.setattr("_metadata_sources.search_crossref_by_title", lambda *args, **kwargs: [preprint, published])

    enriched = enrich_metadata(
        {
            "source_type": "local_pdf",
            "title": "Xu 等 - 2025 - Identifying psychiatric manifestations in outpatients with depression and anxiety a large language-182952",
            "local_pdf_path": "/tmp/mental_health.pdf",
            "metadata_sources": ["local_pdf"],
        }
    )

    assert enriched["title"].startswith("Xu 等 - 2025")
    assert "doi" not in enriched
    assert "venue" not in enriched


def test_enrich_metadata_backfills_arxiv_doi_when_missing(monkeypatch) -> None:
    monkeypatch.setattr("_metadata_sources.safe_fetch_arxiv_entries", lambda *args, **kwargs: [])
    monkeypatch.setattr("_metadata_sources.search_semantic_scholar", lambda *args, **kwargs: [])
    monkeypatch.setattr("_metadata_sources.search_crossref_by_title", lambda *args, **kwargs: [])
    monkeypatch.setattr("_metadata_sources.search_openalex_by_title", lambda *args, **kwargs: [])
    enriched = enrich_metadata({"title": "Example Paper", "arxiv_id": "2302.13971", "metadata_sources": ["seed_record"]})
    assert enriched["doi"] == "10.48550/arXiv.2302.13971"


def test_resolve_reference_arxiv_id_survives_arxiv_failure(monkeypatch) -> None:
    monkeypatch.setattr("_metadata_sources.fetch_arxiv_entries", lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("arxiv down")))

    resolved = resolve_reference("2501.00001")

    assert resolved["status"] == "ok"
    assert resolved["source_type"] == "arxiv_id"
    assert resolved["arxiv_id"] == "2501.00001"
    assert resolved["paper_id"] == "arxiv:2501.00001"
    assert resolved["pdf_url"] == "https://arxiv.org/pdf/2501.00001.pdf"
    assert resolved["identity_confidence"] == "high"


def test_resolve_reference_arxiv_url_survives_arxiv_failure(monkeypatch) -> None:
    monkeypatch.setattr("_metadata_sources.fetch_arxiv_entries", lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("arxiv down")))

    resolved = resolve_reference("https://arxiv.org/abs/2501.00001")

    assert resolved["status"] == "ok"
    assert resolved["source_type"] == "arxiv_url"
    assert resolved["arxiv_id"] == "2501.00001"
    assert resolved["paper_id"] == "arxiv:2501.00001"
    assert resolved["pdf_url"] == "https://arxiv.org/pdf/2501.00001.pdf"
    assert resolved["identity_confidence"] == "high"


def test_collect_metadata_observations_runs_hosts_concurrently_serializes_per_host_and_preserves_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lock = threading.Lock()
    first_call_barrier = threading.Barrier(4, timeout=3.0)
    host_started: set[str] = set()
    inflight_by_host: dict[str, int] = {}
    max_inflight_by_host: dict[str, int] = {}
    calls_by_host: dict[str, list[str]] = {}
    global_inflight = 0
    global_max_inflight = 0

    host_delays = {
        "crossref": 0.08,
        "openalex": 0.05,
        "semanticscholar": 0.02,
        "arxiv": 0.06,
    }
    sequential_sleep_total = sum(delay * 2 for delay in host_delays.values())

    def track_call(host: str, kind: str) -> None:
        nonlocal global_inflight, global_max_inflight
        wait_on_barrier = False
        with lock:
            if host not in host_started:
                host_started.add(host)
                wait_on_barrier = True
            inflight_by_host[host] = inflight_by_host.get(host, 0) + 1
            max_inflight_by_host[host] = max(
                max_inflight_by_host.get(host, 0),
                inflight_by_host[host],
            )
            calls_by_host.setdefault(host, []).append(kind)
            global_inflight += 1
            global_max_inflight = max(global_max_inflight, global_inflight)
        if wait_on_barrier:
            first_call_barrier.wait()
        time.sleep(host_delays[host])

    def finish_call(host: str) -> None:
        nonlocal global_inflight
        with lock:
            inflight_by_host[host] -= 1
            global_inflight -= 1

    title = "Concurrent Metadata Paper"
    doi = "10.1234/concurrent"
    arxiv_id = "2501.12345"

    def fake_crossref_doi(value: str) -> dict[str, object]:
        track_call("crossref", "doi")
        try:
            return {"title": title, "doi": value, "metadata_sources": ["crossref"]}
        finally:
            finish_call("crossref")

    def fake_crossref_title(value: str, *, limit: int = 5) -> list[dict[str, object]]:
        track_call("crossref", "title")
        try:
            return [{"title": value, "doi": doi, "metadata_sources": ["crossref"]}]
        finally:
            finish_call("crossref")

    def fake_openalex_doi(value: str) -> dict[str, object]:
        track_call("openalex", "doi")
        try:
            return {"title": title, "doi": value, "metadata_sources": ["openalex"]}
        finally:
            finish_call("openalex")

    def fake_openalex_title(value: str, *, limit: int = 5) -> list[dict[str, object]]:
        track_call("openalex", "title")
        try:
            return [{"title": value, "doi": doi, "metadata_sources": ["openalex"]}]
        finally:
            finish_call("openalex")

    def fake_semantic_scholar(query: str, *, limit: int = 5) -> list[dict[str, object]]:
        kind = "doi" if query == doi else "title"
        track_call("semanticscholar", kind)
        try:
            return [{"title": title, "doi": doi, "metadata_sources": ["semantic_scholar"]}]
        finally:
            finish_call("semanticscholar")

    def fake_arxiv(*, search_query: str = "", id_list: str = "", max_results: int = 10) -> list[dict[str, object]]:
        kind = "arxiv_id" if id_list else "title"
        track_call("arxiv", kind)
        try:
            return [{"title": title, "arxiv_id": arxiv_id, "metadata_sources": ["arxiv"]}]
        finally:
            finish_call("arxiv")

    monkeypatch.setattr(_metadata_sources, "fetch_crossref_by_doi", fake_crossref_doi)
    monkeypatch.setattr(_metadata_sources, "search_crossref_by_title", fake_crossref_title)
    monkeypatch.setattr(_metadata_sources, "fetch_openalex_by_doi", fake_openalex_doi)
    monkeypatch.setattr(_metadata_sources, "search_openalex_by_title", fake_openalex_title)
    monkeypatch.setattr(_metadata_sources, "search_semantic_scholar", fake_semantic_scholar)
    monkeypatch.setattr(_metadata_sources, "safe_fetch_arxiv_entries", fake_arxiv)

    started = time.perf_counter()
    observations = _metadata_sources.collect_metadata_observations(
        {"doi": doi, "arxiv_id": arxiv_id, "title": title}
    )
    elapsed = time.perf_counter() - started

    assert global_max_inflight == 4
    assert elapsed < sequential_sleep_total * 0.75
    assert max_inflight_by_host == {
        "crossref": 1,
        "openalex": 1,
        "semanticscholar": 1,
        "arxiv": 1,
    }
    assert calls_by_host == {
        "crossref": ["doi", "title"],
        "openalex": ["doi", "title"],
        "semanticscholar": ["doi", "title"],
        "arxiv": ["arxiv_id", "title"],
    }
    assert [(obs["provider"], obs["retrieved_by"]["kind"]) for obs in observations] == [
        ("crossref", "doi"),
        ("openalex", "doi"),
        ("semantic_scholar", "doi"),
        ("arxiv", "arxiv_id"),
        ("semantic_scholar", "title"),
        ("openalex", "title"),
        ("crossref", "title"),
        ("arxiv", "title"),
    ]
    assert observations[-1]["relation"] == {
        "kind": "arxiv_lookup",
        "match_kind": "title",
        "match_resolution": "unique_exact",
    }


def test_shell_config_value_caches_reads_and_invalidates_on_size_and_mtime(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rc_first = tmp_path / ".zshenv"
    rc_second = tmp_path / ".zshrc"
    rc_first.write_text(
        "\n".join(
            [
                "# comment",
                'export DEEPPAPERNOTE_OUTPUT_DIR="tmp/initial"',
                "DEEPPAPERNOTE_WORKSPACE_OUTPUT_DIR='ws_dir'",
                'export SEMANTIC_SCHOLAR_API_KEY="key_v1"',
                'export SHADOWED_VAR="first"',
                'export SHADOWED_VAR=""',
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    rc_second.write_text(
        'export SHADOWED_VAR="from_second"\nexport ONLY_IN_SECOND="ok"\n',
        encoding="utf-8",
    )
    monkeypatch.setattr(common, "SHELL_CONFIG_FILES", [rc_first, rc_second])
    common._SHELL_CONFIG_CACHE.clear()

    real_read_text = Path.read_text
    read_counts: dict[Path, int] = {}

    def counting_read_text(self: Path, *args: object, **kwargs: object) -> str:
        read_counts[self] = read_counts.get(self, 0) + 1
        return real_read_text(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", counting_read_text)

    assert common.shell_config_value("DEEPPAPERNOTE_OUTPUT_DIR") == "tmp/initial"
    assert common.shell_config_value("DEEPPAPERNOTE_WORKSPACE_OUTPUT_DIR") == "ws_dir"
    assert common.shell_config_value("SEMANTIC_SCHOLAR_API_KEY") == "key_v1"
    assert common.shell_config_value("SHADOWED_VAR") == ""
    assert common.shell_config_value("ONLY_IN_SECOND") == "ok"
    assert common.shell_config_value("NON_EXISTENT_VAR") == ""
    assert read_counts == {rc_first: 1, rc_second: 1}

    # Size change with identical mtime invalidates cache immediately.
    orig_stat = rc_first.stat()
    rc_first.write_text(
        'export DEEPPAPERNOTE_OUTPUT_DIR="tmp/longer_path_value"\n',
        encoding="utf-8",
    )
    os.utime(rc_first, ns=(orig_stat.st_atime_ns, orig_stat.st_mtime_ns))
    assert common.shell_config_value("DEEPPAPERNOTE_OUTPUT_DIR") == "tmp/longer_path_value"
    assert read_counts[rc_first] == 2

    # Mtime change with identical file size invalidates cache immediately.
    sized_stat = rc_first.stat()
    rc_first.write_text(
        'export DEEPPAPERNOTE_OUTPUT_DIR="tmp/mtime_bounced_val"\n',
        encoding="utf-8",
    )
    assert rc_first.stat().st_size == sized_stat.st_size
    os.utime(rc_first, ns=(sized_stat.st_atime_ns, sized_stat.st_mtime_ns + 5_000_000))
    assert common.shell_config_value("DEEPPAPERNOTE_OUTPUT_DIR") == "tmp/mtime_bounced_val"
    assert read_counts[rc_first] == 3
