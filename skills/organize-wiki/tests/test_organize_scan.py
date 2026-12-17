from __future__ import annotations

from pathlib import Path

import scan_library
from organize_helpers import PAPERS, snapshot, write


def scan(run, library: Path) -> dict:
    code, payload = run("scan_library.py", vault=library)
    assert code == 0, payload
    return payload


def by_id(payload: dict) -> dict:
    return {paper["id"]: paper for paper in payload["papers"]}


def test_scan_lists_domains_and_papers(run, library):
    payload = scan(run, library)
    assert payload["status"] == "ok"
    assert payload["language"] == "zh-CN"
    domains = {item["name"]: item for item in payload["domains"]}
    assert set(domains) == {"长视频理解", "大模型", "多智能体", "LLM智能体", "Benchmark"}
    assert domains["长视频理解"]["paper_count"] == 3
    assert domains["长视频理解"]["in_convention"] is False
    papers = by_id(payload)
    assert papers["长视频理解/LVBench"]["title"] == "LVBench: Long Video"
    assert papers["长视频理解/LVBench"]["has_sidecar"] is True
    assert papers["长视频理解/LVBench"]["notes"] == ["LVBench.zh-CN.md"]
    assert papers["长视频理解/LVBench"]["excerpt"] == "LVBench abstract."
    assert papers["Benchmark/PDFOnly"]["pdf_only"] is True
    assert papers["Benchmark/PDFOnly"]["title"] == "PDF Only Paper"


def test_scan_reports_tag_status(run, library):
    papers = by_id(scan(run, library))
    assert papers["长视频理解/LVBench"]["tag_status"] == "ok"
    assert papers["长视频理解/Video_Agent"]["tag_status"] == "multiple"
    assert papers["长视频理解/Video_Agent"]["papers_tags"] == ["papers/大模型", "papers/多模态"]
    assert papers["长视频理解/TimeSpot"]["tag_status"] == "mismatch"
    assert papers["多智能体/Debate"]["tag_status"] == "no_frontmatter"
    assert papers["Benchmark/PDFOnly"]["tag_status"] == "no_note"


def test_scan_reports_anomalies(run, library):
    anomalies = {(item["kind"], item["path"]) for item in scan(run, library)["anomalies"]}
    assert anomalies == {
        ("paper_at_root", "RootPaper"),
        ("loose_file", "长视频理解/Face_Human_Bench.pdf"),
        ("nested_folder", "Benchmark/SWE_bench/SWE-bench inner"),
        ("images_index", "长视频理解/TimeSpot/images/index.md"),
    }


def test_scan_reads_the_domains_file_and_research_memory(run, library):
    write(
        library / "DeepPaperNote/domains.md",
        "﻿---\naliases: [领域分类]\n---\n# 领域分类\n\n## 长视频理解\n\n- 定义：长视频。\n- 收录：长视频问答。\n\n"
        "## Agents\n\n- Definition: LLM agents.\n- Excludes: robotics.\n",
    )
    payload = scan(run, library)
    convention = payload["domains_file"]
    assert convention["exists"] is True and len(convention["sha256"]) == 64
    assert list(convention["domains"]) == ["长视频理解", "Agents"]
    assert convention["domains"]["长视频理解"] == {"definition": "长视频。", "includes": "长视频问答。"}
    assert convention["domains"]["Agents"]["excludes"] == "robotics."
    domains = {item["name"]: item for item in payload["domains"]}
    assert domains["长视频理解"]["in_convention"] is True
    assert payload["research_memory"] == {
        "exists": True, "directions": ["长视频理解的记忆机制"], "not_focus": ["目标检测"],
    }


def test_scan_is_read_only(run, library):
    before = snapshot(library)
    scan(run, library)
    assert snapshot(library) == before


def test_scan_needs_a_vault(run, tmp_path):
    code, payload = run("scan_library.py")
    assert payload["status"] == "needs_vault"
    plain = tmp_path / "plain"
    plain.mkdir()
    code, payload = run("scan_library.py", vault=plain)
    assert payload["status"] == "not_a_vault"


def test_scan_reads_the_configured_papers_dir(run, library):
    payload = scan(run, library)
    assert payload["papers_dir"] == PAPERS


def test_notes_in_a_nested_folder_count_for_the_paper(run, library):
    inner = library / PAPERS / "Benchmark/SWE_bench/SWE-bench inner/SWE-bench.md"
    inner.write_text(inner.read_text(encoding="utf-8").replace("papers/Benchmark", "papers/benchmark"), encoding="utf-8")
    paper = by_id(scan(run, library))["Benchmark/SWE_bench"]
    assert paper["tag_status"] == "mismatch"
    assert paper["papers_tags"] == ["papers/benchmark"]
    assert paper["title"] == "SWE-bench"
    assert paper["pdf_only"] is False


def test_scan_single_pass_frontmatter_tags_title_and_images_walk(run, library):
    folder = library / PAPERS / "Benchmark/FlowPaper"
    note = folder / "FlowPaper.zh-CN.md"
    note.parent.mkdir(parents=True, exist_ok=True)
    # BOM + CRLF + flow-list tags with leading '#' + explicit frontmatter title.
    note.write_bytes(
        (
            "\ufeff---\r\n"
            'title: "Frontmatter Title"\r\n'
            "tags: [#papers/Benchmark, #eval, topic]\r\n"
            "---\r\n\r\n"
            "# H1 Fallback Title\r\n\r\n"
            "### Abstract  \r\n\r\n"
            "![[images/fig1.png]] First abstract sentence.\r\n\r\n"
            "## Method\r\n\r\nBody text.\r\n"
        ).encode("utf-8")
    )
    img_sub = folder / "images/sub"
    img_sub.mkdir(parents=True, exist_ok=True)
    (img_sub / "fig1.png").write_bytes(b"png")
    write(img_sub / "gallery.md", "# gallery\n")

    payload = scan(run, library)
    paper = by_id(payload)["Benchmark/FlowPaper"]
    assert paper["title"] == "Frontmatter Title"
    assert paper["tag_status"] == "ok"
    assert paper["papers_tags"] == ["papers/Benchmark"]
    assert paper["excerpt"] == "First abstract sentence."
    assert paper["has_sidecar"] is False
    anomalies = {(item["kind"], item["path"]) for item in payload["anomalies"]}
    assert ("images_index", "Benchmark/FlowPaper/images/sub/gallery.md") in anomalies


def test_excerpt_parity_edge_cases():
    # Abstract with image embeds stripped.
    assert scan_library.excerpt(
        "# Title\n\n## 摘要\n\n![[a.png]] Hello ![alt](b.png) world.\n\n## 正文\n\nIgnored.\n"
    ) == "Hello world."
    # Case-insensitive English abstract at H3 with trailing spaces.
    assert scan_library.excerpt("# Title\n\n### ABSTRACT \t\n\nEnglish summary.\n") == "English summary."
    # Empty abstract followed by another heading stays empty (matches split behavior).
    assert scan_library.excerpt("# Title\n\n## 摘要\n## 正文\n\nLater body.\n") == ""
    # Abstract heading at EOF without newline falls back to body after H1.
    assert scan_library.excerpt("# Title\n\nIntro paragraph.\n\n## 摘要") == "Intro paragraph."
    # No abstract heading collects body after H1 across sections and truncates to EXCERPT_CHARS.
    long_chunk = "word " * 120
    result = scan_library.excerpt(f"# Title\n\n{long_chunk}\n\n## Sec 2\n\nMore text.\n")
    assert len(result) == scan_library.EXCERPT_CHARS
    assert result.startswith("word word")
    # No headings at all uses entire body.
    assert scan_library.excerpt("Plain body without headings.\n") == "Plain body without headings."
    # Only text before H1 with nothing after H1 falls back to pre-H1 text.
    assert scan_library.excerpt("Pre-heading intro.\n# Title") == "Pre-heading intro."
