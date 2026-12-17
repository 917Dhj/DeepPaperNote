from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

try:
    import fitz  # type: ignore
except ImportError:  # pragma: no cover
    fitz = None

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DECISIONS_SCRIPT = PROJECT_ROOT / "skills" / "deeppapernote" / "scripts" / "plan_figure_table_decisions.py"


def write_json(path: Path, payload: dict) -> Path:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return path


def write_raw_sections(path: Path) -> Path:
    record = {
        "section_id": "sec:method",
        "title": "Method",
        "page_start": 1,
        "page_end": 3,
        "text": "Figure 1. Overview.\n\nTable 1. Main results.",
    }
    path.write_text(json.dumps(record, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def run_decisions(
    tmp_path: Path,
    source_manifest: dict,
    figures: dict,
    assets: dict | None = None,
) -> dict:
    figures = {"output_language": "zh-CN", **figures}
    source_path = write_json(tmp_path / "source_manifest.json", source_manifest)
    figures_path = write_json(tmp_path / "figures.json", figures)
    output_path = tmp_path / "figure_table_decisions.json"
    command = [
            sys.executable,
            str(DECISIONS_SCRIPT),
            "--source-manifest",
            str(source_path),
            "--figures",
            str(figures_path),
            "--output",
            str(output_path),
        ]
    if assets is not None:
        assets_path = write_json(tmp_path / "assets.json", assets)
        command.extend(["--assets", str(assets_path)])
    subprocess.run(command, check=True)
    return json.loads(output_path.read_text(encoding="utf-8"))


def test_figure_table_decisions_cover_every_caption(tmp_path: Path) -> None:
    source_manifest = {
        "paper_id": "paper:figures",
        "captions": {
            "figures": [
                {"id": "Figure 1", "caption": "Overview", "page": 3, "section_id": "sec:method"},
                {
                    "id": "Figure 2",
                    "caption": "Extra analysis",
                    "page": 8,
                    "section_id": "sec:analysis",
                },
            ],
            "tables": [
                {
                    "id": "Table 1",
                    "caption": "Main results",
                    "page": 7,
                    "section_id": "sec:experiment",
                }
            ],
        },
    }
    figures = {
        "output_language": "zh-CN",
        "figure_plan": {
            "figures": [
                {
                    "id": "Figure 1",
                    "kind": "method_overview",
                    "section": "方法主线",
                    "reason": "method overview",
                    "priority": 1,
                    "figure_asset_candidate": {"candidate_status": "usable_candidate"},
                },
                {
                    "id": "Table 1",
                    "section": "关键结果",
                    "reason": "main result table",
                    "priority": 2,
                },
            ]
        }
    }

    payload = run_decisions(tmp_path, source_manifest, figures)
    decisions = {item["source_id"]: item for item in payload["decisions"]}

    assert set(decisions) == {"Figure 1", "Figure 2", "Table 1"}
    assert decisions["Figure 1"]["decision"] == "placeholder"
    assert decisions["Figure 1"]["target_section"] == "方法主线"
    assert decisions["Table 1"]["decision"] == "placeholder"
    assert decisions["Figure 2"]["decision"] == "low_priority"
    assert payload["summary"]["total_items"] == 3
    assert payload["output_language"] == "zh-CN"


def test_figure_table_decisions_reject_mismatched_figure_plan_language(
    tmp_path: Path,
) -> None:
    source_path = write_json(tmp_path / "source_manifest.json", {"captions": {}})
    figures_path = write_json(
        tmp_path / "figures.json",
        {"output_language": "en", "figure_plan": {"figures": []}},
    )

    result = subprocess.run(
        [
            sys.executable,
            str(DECISIONS_SCRIPT),
            "--source-manifest",
            str(source_path),
            "--figures",
            str(figures_path),
            "--language",
            "zh-CN",
        ],
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode != 0
    assert "Figure Plan output_language en does not match resolved output_language zh-CN" in result.stderr


def test_figure_table_decisions_cover_source_corpus_captions(tmp_path: Path) -> None:
    write_raw_sections(tmp_path / "raw_sections.jsonl")
    source_manifest = {
        "paper_id": "paper:source-corpus-figures",
        "raw_sections_path": "raw_sections.jsonl",
        "coverage": {"total_pages": 3},
        "sections": [
            {
                "section_id": "sec:method",
                "title": "Method",
                "page_start": 1,
                "page_end": 3,
            }
        ],
        "pages": [{"page": 1, "section_ids": ["sec:method"]}],
        "captions": {
            "figures": [
                {"id": "Figure 1", "caption": "Overview", "page": 1, "section_id": "sec:method"}
            ],
            "tables": [
                {"id": "Table 1", "caption": "Main results", "page": 2, "section_id": "sec:method"}
            ],
        },
    }
    figures = {
        "figure_plan": {
            "figures": [
                {
                    "id": "Fig. 1",
                    "kind": "method_overview",
                    "section": "方法主线",
                    "reason": "method overview",
                    "priority": 1,
                }
            ]
        }
    }

    payload = run_decisions(tmp_path, source_manifest, figures)
    decisions = {item["source_id"]: item for item in payload["decisions"]}

    assert set(decisions) == {"Figure 1", "Table 1"}
    assert decisions["Figure 1"]["target_section"] == "方法主线"
    assert decisions["Table 1"]["decision"] == "low_priority"
    assert decisions["Table 1"]["reason"] == "caption_detected_but_not_selected_by_figure_plan"


def test_figure_table_decisions_fail_closed_on_visual_defect(tmp_path: Path) -> None:
    source_manifest = {
        "captions": {
            "figures": [{"id": "Fig. 3", "caption": "Architecture", "page": 4}],
            "tables": [],
        }
    }
    figures = {
        "figure_plan": {
            "figures": [
                {
                    "id": "Figure 3",
                    "section": "方法主线",
                    "priority": 1,
                    "figure_asset_candidate": {"candidate_status": "reject_visual_quality"},
                }
            ]
        }
    }

    payload = run_decisions(tmp_path, source_manifest, figures)
    decision = payload["decisions"][0]

    assert decision["decision"] == "visual_defect"
    assert decision["skip_reason"] == "visual_quality_gate_rejected_candidate"


def test_figure_table_decisions_require_visual_review_for_usable_candidate(
    tmp_path: Path,
) -> None:
    source_image = tmp_path / "page_002_fig_figure_1.png"
    source_image.write_bytes(b"candidate-image")
    source_manifest = {
        "paper_id": "paper:figures",
        "captions": {
            "figures": [
                {
                    "id": "Figure 1",
                    "caption": "System overview",
                    "page": 2,
                    "section_id": "sec:method",
                }
            ],
            "tables": [],
        },
    }
    figures = {
        "figure_plan": {
            "figures": [
                {
                    "id": "Figure 1",
                    "kind": "method_overview",
                    "section": "方法主线",
                    "reason": "system overview",
                    "priority": 1,
                    "figure_asset_candidate": {
                        "filename": "page_002_fig_figure_1.png",
                        "path": str(source_image),
                        "candidate_status": "usable_candidate",
                        "quality_signals": {"visual_quality_status": "usable"},
                    },
                }
            ]
        }
    }

    payload = run_decisions(tmp_path, source_manifest, figures)
    decision = payload["decisions"][0]

    assert decision["decision"] == "review_pending"
    assert decision["source_image_sha256"] == hashlib.sha256(b"candidate-image").hexdigest()
    assert decision["visual_review"]["status"] == "pending"
    assert decision["visual_review"]["reviewed_asset_sha256"] == ""
    assert payload["summary"]["by_decision"]["review_pending"] == 1


def test_figure_table_decisions_rerender_selected_candidate_at_300_dpi(
    tmp_path: Path,
) -> None:
    if fitz is None:
        pytest.skip("PyMuPDF is required for selected-candidate rendering.")
    pdf_path = tmp_path / "paper.pdf"
    doc = fitz.open()
    try:
        page = doc.new_page(width=200.0, height=300.0)
        page.draw_rect(fitz.Rect(20.0, 30.0, 180.0, 130.0), width=2.0)
        doc.save(pdf_path)
    finally:
        doc.close()

    preview_path = tmp_path / "page_001.png"
    preview_path.write_bytes(b"page-preview")
    low_res_path = tmp_path / "page_001_fig_figure_1.png"
    low_res_path.write_bytes(b"low-res-candidate")
    source_manifest = {
        "captions": {
            "figures": [{"id": "Figure 1", "caption": "Architecture", "page": 1}],
            "tables": [],
        }
    }
    figures = {
        "figure_plan": {
            "figures": [
                {
                    "id": "Figure 1",
                    "kind": "method_overview",
                    "section": "方法主线",
                    "priority": 1,
                    "figure_asset_candidate": {
                        "filename": low_res_path.name,
                        "path": str(low_res_path),
                        "candidate_status": "usable_candidate",
                    },
                }
            ]
        }
    }
    assets = {
        "pdf_path": str(pdf_path),
        "figure_assets": [
            {
                "label": "Figure 1",
                "page_number": 1,
                "bbox_pt": [20.0, 30.0, 180.0, 130.0],
                "path": str(low_res_path),
                "page_preview_path": str(preview_path),
            }
        ],
    }

    payload = run_decisions(tmp_path, source_manifest, figures, assets)
    decision = payload["decisions"][0]
    reviewed_path = Path(decision["source_image_path"])

    assert reviewed_path.name == "page_001_fig_figure_1_review.png"
    assert reviewed_path.is_file()
    pixmap = fitz.Pixmap(str(reviewed_path))
    assert pixmap.width == 667
    assert pixmap.height == 417
    assert decision["review_evidence"] == {
        "candidate_path": str(reviewed_path),
        "page_preview_path": str(preview_path),
        "source_pdf_path": str(pdf_path),
        "source_page": 1,
        "caption": "Architecture",
        "bbox_pt": [20.0, 30.0, 180.0, 130.0],
        "normalized_bbox": [0.1, 0.1, 0.9, 0.433333],
        "render_dpi": 300,
    }


def test_figure_table_decisions_dedupe_figure_and_fig_variants(tmp_path: Path) -> None:
    source_image = tmp_path / "page_011_fig_figure_14.png"
    source_image.write_bytes(b"figure-14")
    source_manifest = {
        "paper_id": "paper:figures",
        "captions": {
            "figures": [
                {
                    "id": "Figure 14",
                    "caption": "Parallel generation and beam search with OPT-13B on the Alpaca dataset.",
                    "page": 11,
                    "section_id": "sec:experiment",
                },
                {
                    "id": "Fig 14",
                    "caption": "shows the results for beam search with different beam widths.",
                    "page": 11,
                    "section_id": "sec:experiment",
                },
            ],
            "tables": [],
        },
    }
    figures = {
        "figure_plan": {
            "figures": [
                {
                    "id": "Figure 14",
                    "kind": "main_result",
                    "section": "关键结果",
                    "reason": "main result",
                    "priority": 2,
                    "figure_asset_candidate": {
                        "filename": "page_011_fig_figure_14.png",
                        "path": str(source_image),
                        "candidate_status": "usable_candidate",
                    },
                }
            ]
        }
    }

    payload = run_decisions(tmp_path, source_manifest, figures)

    assert payload["summary"]["total_items"] == 1
    assert payload["decisions"][0]["source_id"] == "Figure 14"
    assert payload["decisions"][0]["decision"] == "review_pending"


def test_figure_table_decisions_insert_selected_usable_figure_regardless_priority(
    tmp_path: Path,
) -> None:
    source_image = tmp_path / "page_002_fig_figure_1.png"
    source_image.write_bytes(b"figure-1")
    source_manifest = {
        "captions": {
            "figures": [{"id": "Figure 1", "caption": "Auxiliary distribution", "page": 2}],
            "tables": [],
        }
    }
    figures = {
        "figure_plan": {
            "figures": [
                {
                    "id": "Figure 1",
                    "kind": "data_or_task",
                    "section": "数据与任务定义",
                    "priority": 3,
                    "figure_asset_candidate": {
                        "filename": "page_002_fig_figure_1.png",
                        "path": str(source_image),
                        "candidate_status": "usable_candidate",
                    },
                }
            ]
        }
    }

    payload = run_decisions(tmp_path, source_manifest, figures)
    decision = payload["decisions"][0]

    assert decision["decision"] == "review_pending"
    assert decision["plan_kind"] == "data_or_task"


def test_figure_table_decisions_insert_selected_usable_tables(tmp_path: Path) -> None:
    source_image = tmp_path / "page_005_fig_table_2.png"
    source_image.write_bytes(b"table-2")
    source_manifest = {
        "captions": {
            "figures": [],
            "tables": [{"id": "Table 2", "caption": "Main results", "page": 5}],
        }
    }
    figures = {
        "figure_plan": {
            "figures": [
                {
                    "id": "Table 2",
                    "section": "关键结果",
                    "priority": 1,
                    "figure_asset_candidate": {
                        "filename": "page_005_fig_table_2.png",
                        "path": str(source_image),
                        "candidate_status": "usable_candidate",
                    },
                }
            ]
        }
    }

    payload = run_decisions(tmp_path, source_manifest, figures)
    decision = payload["decisions"][0]

    assert decision["decision"] == "review_pending"
    assert decision["skip_reason"] == ""


@pytest.mark.parametrize(
    ("items", "expected"),
    (
        (
            [("figure", "Figure 1"), ("table", "Table 3"), ("figure", "Figure S2")],
            ["figure_1.png", "table_3.png", "figure_s2.png"],
        ),
        (
            [("figure", "Figure 3a"), ("figure", "Figure 3b")],
            ["figure_3a.png", "figure_3b.png"],
        ),
        (
            [("figure", "Fig. 3"), ("figure", "Figure 3"), ("figure", "FIG. 3")],
            ["figure_3.png", "figure_3_2.png", "figure_3_3.png"],
        ),
        (
            # A real label keeps its own name; a duplicate's suffix steps around it.
            [("figure", "Figure 3"), ("figure", "Figure 3"), ("figure", "Figure 3.2")],
            ["figure_3.png", "figure_3_3.png", "figure_3_2.png"],
        ),
        (
            [("figure", ""), ("table", "表 ?"), ("figure", "图"), ("", "")],
            [
                "figure_unlabeled.png",
                "table_unlabeled.png",
                "figure_unlabeled_2.png",
                "item_unlabeled.png",
            ],
        ),
        (
            [("table", "Table 3."), ("figure", "Extended Data Fig. 4"), ("table", "4")],
            ["table_3.png", "extended_data_figure_4.png", "table_4.png"],
        ),
    ),
)
def test_vault_image_filenames_are_label_named_unique_and_stable(
    items: list[tuple[str, str]], expected: list[str]
) -> None:
    from plan_figure_table_decisions import vault_image_filenames

    records = [{"kind": kind, "label": label} for kind, label in items]

    assert vault_image_filenames(records) == expected
    assert vault_image_filenames(records) == expected


def test_figure_table_decisions_keep_subfigure_labels_apart(tmp_path: Path) -> None:
    images = []
    for name in ("page_004_fig_figure_3a.png", "page_004_fig_figure_3b.png"):
        image = tmp_path / name
        image.write_bytes(name.encode())
        images.append(image)
    source_manifest = {
        "captions": {
            "figures": [
                {"id": "Figure 3a", "caption": "Left panel", "page": 4},
                {"id": "Figure 3b", "caption": "Right panel", "page": 4},
            ],
            "tables": [],
        }
    }
    figures = {
        "figure_plan": {
            "figures": [
                {
                    "id": label,
                    "section": "关键结果",
                    "priority": 1,
                    "figure_asset_candidate": {
                        "filename": image.name,
                        "path": str(image),
                        "candidate_status": "usable_candidate",
                    },
                }
                for label, image in zip(("Figure 3a", "Figure 3b"), images)
            ]
        }
    }

    payload = run_decisions(tmp_path, source_manifest, figures)

    assert [item["relative_markdown_embed"] for item in payload["decisions"]] == [
        "![Figure 3a](images/figure_3a.png)",
        "![Figure 3b](images/figure_3b.png)",
    ]


def test_300_dpi_pil_vs_mupdf_pixel_exact_parity_and_pil_none_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if fitz is None:
        pytest.skip("PyMuPDF is required for selected-candidate rendering.")
    import common
    import plan_figure_table_decisions as pftd

    pdf_path = tmp_path / "paper.pdf"
    doc = fitz.open()
    try:
        page1 = doc.new_page(width=200.0, height=300.0)
        page1.draw_rect(
            fitz.Rect(15.0, 20.0, 185.0, 120.0),
            color=(0.1, 0.3, 0.7),
            fill=(0.92, 0.96, 1.0),
            width=2.0,
        )
        page1.insert_text((25.0, 70.0), "Figure 1A: vector & text", fontsize=10)
        page1.draw_rect(
            fitz.Rect(15.0, 150.0, 185.0, 260.0),
            color=(0.7, 0.2, 0.1),
            fill=(1.0, 0.95, 0.92),
            width=1.5,
        )
        page1.insert_text((25.0, 200.0), "Figure 1B: second crop on page 1", fontsize=10)

        page2 = doc.new_page(width=200.0, height=300.0)
        page2.draw_rect(
            fitz.Rect(20.0, 40.0, 180.0, 180.0),
            color=(0.1, 0.5, 0.2),
            fill=(0.92, 1.0, 0.94),
            width=2.0,
        )
        page2.insert_text((30.0, 110.0), "Table 1: page 2 crop", fontsize=10)
        doc.save(pdf_path)
    finally:
        doc.close()

    def build_fixture(run_dir: Path) -> tuple[dict, dict, dict, Path]:
        run_dir.mkdir(parents=True, exist_ok=True)
        specs = [
            ("figure", "Figure 1a", 1, [15.0, 20.0, 185.0, 120.0]),
            ("figure", "Figure 1b", 1, [15.0, 150.0, 185.0, 260.0]),
            ("table", "Table 1", 2, [20.0, 40.0, 180.0, 180.0]),
        ]
        manifest_figs = []
        manifest_tables = []
        plan_figs = []
        fig_assets = []
        for kind, label, page_num, bbox in specs:
            low_res = run_dir / f"page_{page_num:03d}_{label.lower().replace(' ', '_')}.png"
            low_res.write_bytes(b"low-res")
            entry = {"id": label, "caption": f"Caption for {label}", "page": page_num}
            if kind == "figure":
                manifest_figs.append(entry)
            else:
                manifest_tables.append(entry)
            plan_figs.append(
                {
                    "id": label,
                    "kind": "method_overview" if kind == "figure" else "table_result",
                    "section": "方法主线",
                    "priority": 1,
                    "figure_asset_candidate": {
                        "filename": low_res.name,
                        "path": str(low_res),
                        "candidate_status": "usable_candidate",
                    },
                }
            )
            fig_assets.append(
                {
                    "label": label,
                    "page_number": page_num,
                    "bbox_pt": bbox,
                    "path": str(low_res),
                    "page_preview_path": str(run_dir / f"page_{page_num:03d}.png"),
                }
            )
        source_manifest = {
            "paper_id": "paper:parity",
            "raw_sections_path": str(run_dir / "nonexistent_raw_sections.jsonl"),
            "captions": {"figures": manifest_figs, "tables": manifest_tables},
        }
        manifest_path = write_json(run_dir / "source_manifest.json", source_manifest)
        figures = {"output_language": "zh-CN", "figure_plan": {"figures": plan_figs}}
        assets = {"pdf_path": str(pdf_path), "figure_assets": fig_assets}
        return source_manifest, figures, assets, manifest_path

    pil_manifest, pil_figures, pil_assets, pil_manifest_path = build_fixture(tmp_path / "pil_run")
    open_calls: list[Path] = []
    displaylist_pages: list[int] = []
    disk_hash_calls: list[str] = []

    real_open = common.fitz.open

    class _TrackedPage:
        def __init__(self, page) -> None:
            self._page = page

        @property
        def rect(self):
            return self._page.rect

        def get_displaylist(self):
            displaylist_pages.append(self._page.number + 1)
            return self._page.get_displaylist()

    class _TrackedDoc:
        def __init__(self, inner) -> None:
            self._inner = inner

        def __getitem__(self, index: int):
            return _TrackedPage(self._inner[index])

        def close(self) -> None:
            self._inner.close()

    def tracked_open(path, *args, **kwargs):
        open_calls.append(Path(path))
        return _TrackedDoc(real_open(path, *args, **kwargs))

    real_file_sha256 = pftd.file_sha256

    def tracked_file_sha256(path: str) -> str:
        disk_hash_calls.append(path)
        return real_file_sha256(path)

    monkeypatch.setattr(common.fitz, "open", tracked_open)
    monkeypatch.setattr(pftd, "file_sha256", tracked_file_sha256)

    pil_decisions = pftd.build_decisions(
        pil_manifest,
        pil_figures,
        str(pil_manifest_path),
        pil_assets,
    )

    assert len(open_calls) == 1
    assert displaylist_pages == [1, 2]
    assert disk_hash_calls == []
    assert len(pil_decisions) == 3
    for item in pil_decisions:
        out_path = Path(item["source_image_path"])
        assert out_path.is_file()
        assert item["source_image_sha256"] == hashlib.sha256(out_path.read_bytes()).hexdigest()
        assert item["review_evidence"]["render_dpi"] == 300

    # Now re-run with PIL disabled to verify MuPDF fallback & exact pixel parity.
    monkeypatch.setattr(common.fitz, "open", real_open)
    monkeypatch.setattr(pftd, "Image", None)
    mupdf_manifest, mupdf_figures, mupdf_assets, mupdf_manifest_path = build_fixture(
        tmp_path / "mupdf_run"
    )
    mupdf_decisions = pftd.build_decisions(
        mupdf_manifest,
        mupdf_figures,
        str(mupdf_manifest_path),
        mupdf_assets,
    )

    for pil_item, mupdf_item in zip(pil_decisions, mupdf_decisions):
        pil_pix = fitz.Pixmap(pil_item["source_image_path"])
        mupdf_pix = fitz.Pixmap(mupdf_item["source_image_path"])
        assert (pil_pix.width, pil_pix.height, pil_pix.n) == (
            mupdf_pix.width,
            mupdf_pix.height,
            mupdf_pix.n,
        )
        assert pil_pix.samples == mupdf_pix.samples
        assert pil_item["review_evidence"]["normalized_bbox"] == mupdf_item["review_evidence"]["normalized_bbox"]


def test_encode_pixmap_png_falls_back_on_nonstandard_stride_or_colorspace() -> None:
    import plan_figure_table_decisions as pftd

    class _FakePixmap:
        def __init__(self, n: int, alpha: int, width: int, height: int, stride: int) -> None:
            self.n = n
            self.alpha = alpha
            self.width = width
            self.height = height
            self.stride = stride
            self.samples = b"\x00" * (stride * height)
            self.tobytes_calls = 0

        def tobytes(self, fmt: str) -> bytes:
            assert fmt == "png"
            self.tobytes_calls += 1
            return b"fallback-png"

    cmyk_pix = _FakePixmap(n=4, alpha=0, width=4, height=4, stride=16)
    padded_pix = _FakePixmap(n=3, alpha=0, width=4, height=4, stride=16)

    assert pftd._encode_pixmap_png(cmyk_pix) == b"fallback-png"
    assert cmyk_pix.tobytes_calls == 1
    assert pftd._encode_pixmap_png(padded_pix) == b"fallback-png"
    assert padded_pix.tobytes_calls == 1
