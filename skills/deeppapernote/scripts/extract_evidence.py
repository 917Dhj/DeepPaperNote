#!/usr/bin/env python3
"""Extract a richer evidence pack from PDF or full text, including candidate chunks and captions."""

from __future__ import annotations

import argparse
import re
from typing import Any

from _evidence_heuristics import (
    extract_dataset_candidates,
    extract_mechanism_flow_sentences,
    extract_metric_claims,
    extract_negative_claims,
    infer_paper_type,
    pick_sentences_by_keywords,
)
from _identity import (
    paper_id_for_record,
    require_accepted_fetch_artifact,
)
from _pdf_text import (
    SECTION_ALIASES,
    normalize_heading,
    split_sentences,
)
from common import (
    emit,
    maybe_load_json_record,
    normalize_whitespace,
)
from contracts import empty_evidence_pack

# Connections match the whole bibliography against the vault, not just its first page.
from source_corpus import SourceCorpus, SourceCorpusLoadError, load_source_corpus, validate_source_corpus


CORE_SECTIONS = ("introduction", "method", "experiment")
CAPTION_LIST_LIMIT = 48
APPENDIX_EVIDENCE_CATEGORIES = (
    "ablation",
    "implementation_details",
    "dataset_details",
    "extra_results",
    "qualitative_examples",
)


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__ or "extract evidence")
    p.add_argument("--input", default="", help="Successful fetch JSON path or JSON artifact.")
    p.add_argument("--source-manifest", required=True, help="Source Corpus source_manifest.json path.")
    p.add_argument("--output", default="", help="Output JSON path.")
    p.add_argument("--max-chunks-per-section", type=int, default=12, help="Maximum number of candidate chunks to keep per section.")
    return p


def ensure_record(input_value: str) -> dict:
    record = maybe_load_json_record(input_value)
    if record is None:
        raise SystemExit("extract_evidence.py requires a JSON acquisition artifact.")
    return dict(require_accepted_fetch_artifact(record, "extract_evidence.py"))


def build_items(sentences: list[str], section: str) -> list[dict]:
    items = []
    for sentence in sentences:
        cleaned = normalize_whitespace(sentence)
        if not cleaned:
            continue
        items.append(
            {
                "claim": cleaned,
                "evidence": cleaned,
                "source_section": section,
                "page_hint": "",
            }
        )
    return items


def language_hint_for_text(text: str) -> str:
    cjk_chars = len(re.findall(r"[\u3400-\u9fff]", text or ""))
    latin_chars = len(re.findall(r"[A-Za-z]", text or ""))
    total = cjk_chars + latin_chars
    if total == 0:
        return "unknown"
    cjk_ratio = cjk_chars / total
    latin_ratio = latin_chars / total
    if cjk_ratio >= 0.6:
        return "zh"
    if latin_ratio >= 0.6:
        return "en"
    return "mixed"


def section_text_with_source(
    section_map: dict[str, str],
    section: str,
    fallback: str = "",
) -> tuple[str, str]:
    text = section_map.get(section, "")
    if text:
        return text, section
    if fallback:
        return fallback, "abstract"
    return "", ""


def build_section_extraction_coverage(
    section_map: dict[str, str],
    section_sources: dict[str, str],
) -> dict:
    core_sections_found = [section for section in CORE_SECTIONS if section_map.get(section)]
    missing_core_sections = [section for section in CORE_SECTIONS if section not in core_sections_found]
    fallback_sections = [
        section
        for section, source in section_sources.items()
        if section != "abstract" and source == "abstract"
    ]
    if len(core_sections_found) >= len(CORE_SECTIONS):
        coverage_status = "good"
    elif core_sections_found:
        coverage_status = "partial"
    else:
        coverage_status = "poor"
    return {
        "coverage_status": coverage_status,
        "recognized_sections": list(section_map.keys()),
        "core_sections_found": core_sections_found,
        "missing_core_sections": missing_core_sections,
        "section_text_chars": {
            section: len(normalize_whitespace(text))
            for section, text in section_map.items()
            if normalize_whitespace(text)
        },
        "fallback_sections": fallback_sections,
    }


def source_corpus_error_payload(issues: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "status": "error",
        "script": "extract_evidence.py",
        "error": "source_corpus_invalid",
        "source_corpus_issues": issues,
    }


def ensure_source_corpus(source_manifest_path: str, output_path: str = "") -> SourceCorpus:
    try:
        corpus = load_source_corpus(source_manifest_path)
    except SourceCorpusLoadError as exc:
        emit(
            source_corpus_error_payload(
                [
                    {
                        "code": "source_corpus_load_error",
                        "severity": "error",
                        "message": str(exc),
                        "path": source_manifest_path,
                    }
                ]
            ),
            output_path,
        )
        raise SystemExit(1) from exc

    issues = validate_source_corpus(corpus)
    if issues:
        emit(source_corpus_error_payload(issues), output_path)
        raise SystemExit(1)
    return corpus


def record_from_source_corpus(corpus: SourceCorpus, input_value: str) -> dict:
    manifest = corpus.manifest
    record = {
        key: manifest.get(key, "")
        for key in ("paper_id", "title", "abstract", "doi", "arxiv_id", "url")
        if manifest.get(key)
    }
    if input_value:
        input_record = ensure_record(input_value)
        for key, value in input_record.items():
            if value not in ("", None):
                record[key] = value
    return record


def source_section_key(record: dict[str, Any]) -> str:
    for key in ("kind", "title", "section_id"):
        normalized = normalize_heading(str(record.get(key, "")).replace("_", " "))
        if not normalized:
            continue
        for section, aliases in SECTION_ALIASES.items():
            if normalized == section or normalized in aliases:
                return section
        if normalized in {"appendix", "appendices", "supplementary material", "附录", "补充材料"}:
            return "appendix"
    kind = normalize_whitespace(str(record.get("kind", ""))).lower()
    return kind if kind else ""


def section_texts_from_source_corpus(corpus: SourceCorpus) -> dict[str, str]:
    sections: dict[str, list[str]] = {}
    for record in corpus.raw_sections:
        text = normalize_whitespace(str(record.get("text", "")))
        section = source_section_key(record)
        if not text or not section:
            continue
        sections.setdefault(section, []).append(text)
    return {
        section: normalize_whitespace(" ".join(texts))
        for section, texts in sections.items()
        if normalize_whitespace(" ".join(texts))
    }


def page_hint_for_caption(item: dict[str, Any]) -> str:
    pages = item.get("pages")
    page = pages[0] if isinstance(pages, list) and pages else item.get("page")
    if page in ("", None):
        return ""
    return f"p.{page}"


def captions_from_source_corpus(corpus: SourceCorpus, kind: str) -> list[dict]:
    captions: list[dict] = []
    for item in corpus.caption_items():
        if item.get("kind") != kind:
            continue
        caption = {
            "id": normalize_whitespace(str(item.get("id", ""))),
            "caption": normalize_whitespace(str(item.get("caption", ""))),
        }
        page_hint = normalize_whitespace(str(item.get("page_hint", ""))) or page_hint_for_caption(item)
        section_id = normalize_whitespace(str(item.get("section_id", "")))
        if page_hint:
            caption["page_hint"] = page_hint
        if section_id:
            caption["section_id"] = section_id
        if caption["id"] and caption["caption"]:
            captions.append(caption)
    return captions[:CAPTION_LIST_LIMIT]


def pdf_coverage_from_source_corpus(corpus: SourceCorpus) -> dict:
    coverage = corpus.coverage()
    truncation = corpus.truncation()
    appendix_index = corpus.manifest.get("appendix_index", {})
    appendix_start_page = coverage.get("appendix_start_page")
    if not appendix_start_page and isinstance(appendix_index, dict):
        appendix_start_page = appendix_index.get("start_page")
    return {
        "total_pages": coverage.get("total_pages"),
        "text_max_pages": coverage.get("text_max_pages"),
        "text_pages_extracted": coverage.get("text_pages_extracted"),
        "text_pages_scanned": coverage.get("text_pages_scanned")
        or coverage.get("text_pages_extracted"),
        "text_truncated": truncation["text_truncated"],
        "truncated_due_to_page_limit": truncation["truncated_due_to_page_limit"],
        "appendix_detected": bool(coverage.get("appendix_detected") or appendix_start_page),
        "appendix_start_page": appendix_start_page,
        "references_start_page": coverage.get("references_start_page"),
        "section_stop_reason": coverage.get("section_stop_reason", ""),
        "section_stop_page": coverage.get("section_stop_page"),
    }


def appendix_index_from_source_corpus(corpus: SourceCorpus) -> dict:
    appendix_index = corpus.manifest.get("appendix_index", {})
    if isinstance(appendix_index, dict):
        return dict(appendix_index)
    coverage = corpus.coverage()
    return {
        "appendix_detected": bool(coverage.get("appendix_detected")),
        "start_page": coverage.get("appendix_start_page"),
        "sections": [],
        "figure_captions": [],
        "table_captions": [],
    }


def empty_appendix_evidence() -> dict[str, list[dict]]:
    return {category: [] for category in APPENDIX_EVIDENCE_CATEGORIES}


def appendix_evidence_category(sentence: str) -> str:
    lower = sentence.lower()
    if any(token in lower for token in ["ablation", "without", "w/o", "remove", "removing"]):
        if any(token in lower for token in ["drop", "decrease", "worse", "unstable", "fail", "%"]):
            return "ablation"
    if any(
        token in lower
        for token in [
            "learning rate",
            "batch size",
            "optimizer",
            "epoch",
            "hardware",
            "gpu",
            "hyperparameter",
            "implementation",
            "prompt",
            "temperature",
        ]
    ):
        return "implementation_details"
    if re.search(r"\d", sentence) and any(
        token in lower
        for token in ["accuracy", "f1", "auc", "auprc", "score", "result", "outperform", "improv"]
    ):
        return "extra_results"
    if any(
        token in lower
        for token in [
            "dataset",
            "split",
            "training set",
            "validation",
            "test set",
            "annotation",
            "annotator",
            "corpus",
            "participants",
            "samples",
        ]
    ):
        return "dataset_details"
    if any(token in lower for token in ["case study", "qualitative", "example", "failure case"]):
        return "qualitative_examples"
    return ""


def appendix_section_for_page(appendix_index: dict, page_number: int) -> str:
    sections = appendix_index.get("sections", []) if isinstance(appendix_index, dict) else []
    current = "appendix"
    for section in sections:
        if not isinstance(section, dict):
            continue
        section_page = int(section.get("page", 0) or 0)
        if section_page and section_page <= page_number:
            current = normalize_whitespace(str(section.get("title", ""))) or current
    return current


def build_appendix_evidence(
    appendix_pages: list[dict],
    appendix_index: dict,
    *,
    limit_per_category: int = 8,
) -> dict[str, list[dict]]:
    evidence = empty_appendix_evidence()
    seen = set()
    for page in appendix_pages:
        page_number = int(page.get("page", 0) or 0)
        source_section = appendix_section_for_page(appendix_index, page_number)
        for sentence in split_sentences(str(page.get("text", ""))):
            cleaned = normalize_whitespace(sentence)
            if not cleaned:
                continue
            category = appendix_evidence_category(cleaned)
            if not category or len(evidence[category]) >= limit_per_category:
                continue
            marker = f"{category}::{cleaned.lower()}"
            if marker in seen:
                continue
            seen.add(marker)
            evidence[category].append(
                {
                    "evidence": cleaned,
                    "source_section": source_section,
                    "page_hint": f"p.{page_number}" if page_number else "",
                    "kind_hint": category,
                }
            )
    return evidence


_SENTENCE_TERMINATORS = (".", "!", "?", "。", "！", "？")


def _combine_sentence_lists(parts: list[list[str]]) -> list[str]:
    combined: list[str] = []
    for part in parts:
        if not part:
            continue
        if combined and not combined[-1].endswith(_SENTENCE_TERMINATORS):
            combined[-1] = f"{combined[-1]} {part[0]}"
            combined.extend(part[1:])
        else:
            combined.extend(part)
    return combined


def text_chunks(
    text: str,
    *,
    section: str,
    kind_hint: str = "",
    actual_source_section: str = "",
    is_abstract_fallback: bool = False,
    max_chunks: int = 12,
    sentences_per_chunk: int = 2,
    max_chars: int = 520,
    sentences: list[str] | None = None,
) -> list[dict]:
    sentence_list = split_sentences(text) if sentences is None else sentences
    chunks: list[dict] = []
    seen = set()
    for idx in range(0, len(sentence_list), sentences_per_chunk):
        group = sentence_list[idx : idx + sentences_per_chunk]
        if not group:
            continue
        chunk = normalize_whitespace(" ".join(group))
        if not chunk:
            continue
        if len(chunk) > max_chars:
            chunk = chunk[: max_chars - 3].rstrip(" ,;:") + "..."
        marker = chunk.lower()
        if marker in seen:
            continue
        seen.add(marker)
        item = {
            "text": chunk,
            "source_section": section,
            "page_hint": "",
            "kind_hint": kind_hint,
            "actual_source_section": actual_source_section or section,
        }
        if is_abstract_fallback:
            item["is_abstract_fallback"] = True
        chunks.append(item)
        if len(chunks) >= max_chunks:
            break
    return chunks


def first_chunks(chunks: list[dict], limit: int) -> list[dict]:
    return [
        {
            "claim": normalize_whitespace(str(item.get("text", ""))),
            "evidence": normalize_whitespace(str(item.get("text", ""))),
            "source_section": normalize_whitespace(str(item.get("source_section", ""))),
            "page_hint": normalize_whitespace(str(item.get("page_hint", ""))),
        }
        for item in chunks[:limit]
        if normalize_whitespace(str(item.get("text", "")))
    ]


def keyword_chunks(
    text: str,
    keywords: list[str],
    *,
    section: str,
    max_chunks: int = 6,
) -> list[dict]:
    picked = pick_sentences_by_keywords(text, keywords, limit=max_chunks)
    return text_chunks(
        " ".join(picked),
        section=section,
        kind_hint=section,
        max_chunks=max_chunks,
        sentences_per_chunk=1,
    )


def candidate_map(
    *,
    abstract: str,
    intro_text: str,
    method_text: str,
    experiment_text: str,
    conclusion_text: str,
    data_text: str,
    section_sources: dict[str, str],
    max_chunks_per_section: int,
    section_sentences: dict[str, list[str]] | None = None,
) -> dict[str, list[dict]]:
    combined_general = " ".join(
        part
        for part in [abstract, intro_text, method_text, experiment_text, conclusion_text]
        if part
    )
    pre_split = section_sentences or {}
    return {
        "abstract": text_chunks(
            abstract,
            section="abstract",
            kind_hint="abstract",
            actual_source_section="abstract",
            max_chunks=max_chunks_per_section,
            sentences=pre_split.get("abstract"),
        ),
        "introduction": text_chunks(
            intro_text,
            section="introduction",
            kind_hint="problem",
            actual_source_section=section_sources.get("introduction", "introduction"),
            is_abstract_fallback=section_sources.get("introduction") == "abstract",
            max_chunks=max_chunks_per_section,
            sentences=pre_split.get("introduction"),
        ),
        "method": text_chunks(
            method_text,
            section="method",
            kind_hint="method",
            actual_source_section=section_sources.get("method", "method"),
            is_abstract_fallback=section_sources.get("method") == "abstract",
            max_chunks=max_chunks_per_section,
            sentences=pre_split.get("method"),
        ),
        "experiment": text_chunks(
            experiment_text,
            section="experiment",
            kind_hint="results",
            actual_source_section=section_sources.get("experiment", "experiment"),
            is_abstract_fallback=section_sources.get("experiment") == "abstract",
            max_chunks=max_chunks_per_section,
            sentences=pre_split.get("experiment"),
        ),
        "conclusion": text_chunks(
            conclusion_text,
            section="conclusion",
            kind_hint="limitations",
            actual_source_section=section_sources.get("conclusion", "conclusion"),
            is_abstract_fallback=section_sources.get("conclusion") == "abstract",
            max_chunks=max_chunks_per_section,
            sentences=pre_split.get("conclusion"),
        ),
        "data": text_chunks(
            data_text,
            section="data",
            kind_hint="data",
            actual_source_section=section_sources.get("data", "mixed"),
            max_chunks=max_chunks_per_section,
            sentences=pre_split.get("data"),
        ),
        "general": text_chunks(
            combined_general,
            section="general",
            kind_hint="general",
            actual_source_section="mixed",
            max_chunks=max_chunks_per_section,
            sentences=pre_split.get("general"),
        ),
    }


EXPLICIT_COMPLEXITY_RE = re.compile(r"\bO\([^)]{1,80}\)")
TEX_OR_MATH_SIGNAL_RE = re.compile(
    r"\\(?:sum|prod|int|frac|sqrt|log|argmax|argmin)\b|(?:>=|<=)|[\^∑∏∫≤≥≈≠]"
)
SUBSCRIPT_SIGNAL_RE = re.compile(
    r"(?<![A-Za-z0-9])\\?(?P<base>[A-Za-z]+)\s*_\s*(?:\{[^}]{1,30}\}|[A-Za-z0-9])"
)
GREEK_MATH_NAMES = {
    "alpha",
    "beta",
    "gamma",
    "delta",
    "theta",
    "lambda",
    "mu",
    "sigma",
    "phi",
    "psi",
    "omega",
}
CONFIG_ASSIGNMENT_RE = re.compile(
    r"^\s*(?P<lhs>[A-Za-z][A-Za-z0-9_ -]{1,40})\s*=\s*(?P<rhs>[^=]{1,80})\s*$"
)
CONFIG_LHS_RE = re.compile(
    r"\b(?:model|dataset|temperature|lr|learning_rate|batch_size|optimizer|epoch|seed)\b",
    re.IGNORECASE,
)


def looks_like_math_candidate(text: str, kind_hint: str = "") -> bool:
    cleaned = normalize_whitespace(text)
    if not cleaned:
        return False
    if EXPLICIT_COMPLEXITY_RE.search(cleaned):
        return True
    has_signal = bool(TEX_OR_MATH_SIGNAL_RE.search(cleaned))
    if not has_signal:
        for match in SUBSCRIPT_SIGNAL_RE.finditer(cleaned):
            base = match.group("base").lower()
            if len(base) <= 3 or base in GREEK_MATH_NAMES:
                has_signal = True
                break
    if not has_signal:
        return False
    assignment_match = CONFIG_ASSIGNMENT_RE.match(cleaned.rstrip(" .;:"))
    if assignment_match and CONFIG_LHS_RE.search(assignment_match.group("lhs")):
        return False
    return True


_COMPLEXITY_EQ_RE = re.compile(r"O\([^)]*\)")
_OBJECTIVE_EQ_RE = re.compile(r"\bp\([^)]*\)\s*=\s*[^.]{1,120}")
_METRIC_EQ_RE = re.compile(r"\b(?:L|Loss|Err|ELBO|FID|IS|NLL)[A-Za-z0-9_]*\s*=\s*[^.]{1,120}")
_SCALING_LAW_EQ_RE = re.compile(r"[A-Za-z][A-Za-z0-9_]*\s*=\s*\([^)]*\)\s*\^[^\s,.;]+")
_COMPARISON_OP_RE = re.compile(r">=|<=|≤|≥|≈|≠")
_COMPARISON_EQ_RE = re.compile(
    r"[A-Za-z][A-Za-z0-9_{}()\\^\s]{0,60}\s*(?:>=|<=|≤|≥|≈|≠)\s*[A-Za-z][A-Za-z0-9_{}()\\^\s]{0,60}"
)
_GENERIC_EQ_RE = re.compile(r"[A-Za-z][A-Za-z0-9_]*\s*=\s*[^.]{1,100}")


def _merge_spans(spans: list[tuple[int, int]]) -> list[tuple[int, int]]:
    if not spans:
        return []
    merged: list[tuple[int, int]] = []
    cur_start, cur_end = spans[0]
    for start, end in spans[1:]:
        if start <= cur_end:
            if end > cur_end:
                cur_end = end
        else:
            merged.append((cur_start, cur_end))
            cur_start, cur_end = start, end
    merged.append((cur_start, cur_end))
    return merged


def _objective_eq_windows(text: str) -> list[tuple[int, int]]:
    if "=" not in text or "p(" not in text:
        return []
    n = len(text)
    spans: list[tuple[int, int]] = []
    pos = text.find("p(")
    while pos != -1:
        close = text.find(")", pos + 2)
        if close != -1:
            after = close + 1
            while after < n and text[after].isspace():
                after += 1
            if after < n and text[after] == "=":
                right = after + 1
                while right < n and text[right].isspace():
                    right += 1
                spans.append((pos, min(n, right + 120)))
        pos = text.find("p(", pos + 2)
    return _merge_spans(spans)


def _equals_eq_windows(text: str, rhs_len: int) -> list[tuple[int, int]]:
    if "=" not in text:
        return []
    n = len(text)
    spans: list[tuple[int, int]] = []
    pos = text.find("=")
    while pos != -1:
        left = pos
        while left > 0 and text[left - 1].isspace():
            left -= 1
        while (
            left > 0
            and text[left - 1].isascii()
            and (text[left - 1].isalnum() or text[left - 1] == "_")
        ):
            left -= 1
        right = pos + 1
        while right < n and text[right].isspace():
            right += 1
        spans.append((left, min(n, right + rhs_len)))
        pos = text.find("=", pos + 1)
    return _merge_spans(spans)


def _scaling_law_eq_windows(text: str) -> list[tuple[int, int]]:
    if "=" not in text or "^" not in text:
        return []
    n = len(text)
    spans: list[tuple[int, int]] = []
    pos = text.find("=")
    while pos != -1:
        right = pos + 1
        while right < n and text[right].isspace():
            right += 1
        if right < n and text[right] == "(":
            close = text.find(")", right + 1)
            if close != -1:
                after = close + 1
                while after < n and text[after].isspace():
                    after += 1
                if after < n and text[after] == "^":
                    end = after + 1
                    while end < n and not text[end].isspace() and text[end] not in ",.;":
                        end += 1
                    left = pos
                    while left > 0 and text[left - 1].isspace():
                        left -= 1
                    while (
                        left > 0
                        and text[left - 1].isascii()
                        and (text[left - 1].isalnum() or text[left - 1] == "_")
                    ):
                        left -= 1
                    spans.append((left, end))
        pos = text.find("=", pos + 1)
    return _merge_spans(spans)


def _comparison_eq_windows(text: str) -> list[tuple[int, int]]:
    n = len(text)
    spans: list[tuple[int, int]] = []
    for match in _COMPARISON_OP_RE.finditer(text):
        right = match.end()
        while right < n and text[right].isspace():
            right += 1
        if right >= n or not (text[right].isascii() and text[right].isalpha()):
            continue
        left = match.start()
        while left > 0 and text[left - 1].isspace():
            left -= 1
        spans.append((max(0, left - 61), min(n, right + 61)))
    return _merge_spans(spans)


def _iter_matches_in_windows(
    pattern: re.Pattern[str],
    text: str,
    windows: list[tuple[int, int]],
):
    for start, end in windows:
        yield from pattern.finditer(text, start, end)


def extract_equation_candidates(
    *,
    full_text: str,
    method_text: str,
    experiment_text: str,
    conclusion_text: str,
    limit: int = 8,
    equation_context_sentences: list[str] | None = None,
) -> list[dict]:
    candidates: list[dict] = []
    seen = set()

    def add_candidate(text: str, section: str, kind_hint: str) -> None:
        cleaned = normalize_whitespace(text)
        if not looks_like_math_candidate(cleaned, kind_hint):
            return
        marker = cleaned.lower()
        if marker in seen:
            return
        seen.add(marker)
        candidates.append(
            {
                "equation": cleaned,
                "source_section": section,
                "kind_hint": kind_hint,
            }
        )

    source_text = full_text or ""
    if "O(" in source_text:
        for match in _COMPLEXITY_EQ_RE.finditer(source_text):
            add_candidate(match.group(0), "method", "complexity")
            if len(candidates) >= limit:
                return candidates

    has_equals = "=" in source_text
    if has_equals:
        for match in _iter_matches_in_windows(
            _OBJECTIVE_EQ_RE, source_text, _objective_eq_windows(source_text)
        ):
            add_candidate(match.group(0), "method", "objective")
            if len(candidates) >= limit:
                return candidates

        for match in _iter_matches_in_windows(
            _METRIC_EQ_RE, source_text, _equals_eq_windows(source_text, 120)
        ):
            add_candidate(match.group(0), "experiment", "metric_equation")
            if len(candidates) >= limit:
                return candidates

        for match in _iter_matches_in_windows(
            _SCALING_LAW_EQ_RE, source_text, _scaling_law_eq_windows(source_text)
        ):
            add_candidate(match.group(0), "experiment", "scaling_law")
            if len(candidates) >= limit:
                return candidates

    for match in _iter_matches_in_windows(
        _COMPARISON_EQ_RE, source_text, _comparison_eq_windows(source_text)
    ):
        add_candidate(match.group(0), "method", "comparison_equation")
        if len(candidates) >= limit:
            return candidates

    if has_equals:
        for match in _iter_matches_in_windows(
            _GENERIC_EQ_RE, source_text, _equals_eq_windows(source_text, 100)
        ):
            add_candidate(match.group(0), "method", "equation")
            if len(candidates) >= limit:
                return candidates

    equation_sentences = pick_sentences_by_keywords(
        ""
        if equation_context_sentences is not None
        else " ".join(part for part in [method_text, experiment_text, conclusion_text] if part),
        [
            "objective",
            "loss",
            "likelihood",
            "probability",
            "optimiz",
            "maximize",
            "minimize",
            "complexity",
            "scaling law",
            "equation",
        ],
        limit=limit,
        sentences=equation_context_sentences,
    )
    for sentence in equation_sentences:
        section = "method"
        lower = sentence.lower()
        if "scaling" in lower or "loss" in lower or "err" in lower:
            section = "experiment"
        add_candidate(sentence, section, "formula_context")
        if len(candidates) >= limit:
            break

    return candidates[:limit]


def evidence_quality(pack: dict) -> str:
    score = 0
    core_score = 0
    candidate_chunks = pack.get("candidate_chunks", {}) or {}
    coverage = pack.get("section_extraction_coverage", {}) or {}
    core_sections_found = coverage.get("core_sections_found", []) if isinstance(coverage, dict) else []
    if core_sections_found:
        core_score = len([section for section in CORE_SECTIONS if section in core_sections_found])
    else:
        for section in CORE_SECTIONS:
            chunks = candidate_chunks.get(section, []) or []
            if any(
                isinstance(chunk, dict)
                and not chunk.get("is_abstract_fallback")
                and chunk.get("actual_source_section", section) != "abstract"
                for chunk in chunks
            ):
                core_score += 1
    score += core_score
    if pack.get("equation_candidates"):
        score += 1
    if pack.get("figure_captions"):
        score += 1
    if pack.get("table_captions"):
        score += 1
    if core_score == 0:
        return "low"
    if score >= 6:
        return "high"
    if score >= 3:
        return "medium"
    return "low"


def main() -> None:
    args = parser().parse_args()
    extraction_failures: list[str] = []
    corpus = ensure_source_corpus(args.source_manifest, args.output)
    record = record_from_source_corpus(corpus, args.input)
    section_map = section_texts_from_source_corpus(corpus)
    full_text = corpus.full_text()
    pdf_coverage = pdf_coverage_from_source_corpus(corpus)
    appendix_index = appendix_index_from_source_corpus(corpus)
    appendix_pages = corpus.appendix_text_pages()
    appendix_evidence = build_appendix_evidence(appendix_pages, appendix_index)
    figure_captions = captions_from_source_corpus(corpus, "figure")
    table_captions = captions_from_source_corpus(corpus, "table")
    language_hint = corpus.language_hint()

    paper_type, paper_type_rationale = infer_paper_type(record.get("title", ""), record.get("abstract", ""))

    metadata_abstract = normalize_whitespace(str(record.get("abstract", "")).strip())
    abstract = metadata_abstract or normalize_whitespace(section_map.get("abstract", ""))
    intro_text, intro_source = section_text_with_source(section_map, "introduction", abstract)
    method_text, method_source = section_text_with_source(section_map, "method", abstract)
    if section_map.get("experiment"):
        experiment_text = section_map["experiment"]
        experiment_source = "experiment"
    elif section_map.get("conclusion"):
        experiment_text = section_map["conclusion"]
        experiment_source = "conclusion"
    else:
        experiment_text = abstract
        experiment_source = "abstract" if abstract else ""
    conclusion_text, conclusion_source = section_text_with_source(section_map, "conclusion", abstract)
    mechanism_caption_text = " ".join(
        item.get("caption", "")
        for item in figure_captions
        if isinstance(item, dict)
        and any(token in str(item.get("caption", "")).lower() for token in ["pipeline", "framework", "overview", "architecture", "system", "workflow", "stage"])
    )
    data_text = " ".join(
        part
        for part in [
            section_map.get("abstract", ""),
            section_map.get("introduction", ""),
            section_map.get("method", ""),
            section_map.get("data", ""),
            section_map.get("experiment", ""),
        ]
        if part
    )
    section_sources = {
        "abstract": "abstract",
        "introduction": intro_source,
        "method": method_source,
        "experiment": experiment_source,
        "conclusion": conclusion_source,
        "data": "data" if section_map.get("data") else "mixed",
    }
    section_extraction_coverage = build_section_extraction_coverage(section_map, section_sources)
    if (
        section_extraction_coverage["coverage_status"] == "poor"
        and "section_coverage_poor" not in extraction_failures
    ):
        extraction_failures.append("section_coverage_poor")

    split_cache: dict[str, list[str]] = {}

    def sentences_for(text: str) -> list[str]:
        if not text:
            return []
        cached = split_cache.get(text)
        if cached is None:
            cached = split_sentences(text)
            split_cache[text] = cached
        return cached

    abstract_sentences = sentences_for(abstract)
    intro_sentences = sentences_for(intro_text)
    method_section_sentences = sentences_for(method_text)
    experiment_sentences = sentences_for(experiment_text)
    conclusion_sentences = sentences_for(conclusion_text)
    mechanism_caption_sentences = sentences_for(mechanism_caption_text)
    data_sentences_all = _combine_sentence_lists(
        [
            sentences_for(section_map.get("abstract", "")),
            sentences_for(section_map.get("introduction", "")),
            sentences_for(section_map.get("method", "")),
            sentences_for(section_map.get("data", "")),
            sentences_for(section_map.get("experiment", "")),
        ]
    )
    general_sentences_all = _combine_sentence_lists(
        [
            abstract_sentences,
            intro_sentences,
            method_section_sentences,
            experiment_sentences,
            conclusion_sentences,
        ]
    )
    task_sentences_all = _combine_sentence_lists(
        [abstract_sentences, intro_sentences, method_section_sentences]
    )
    mechanism_sentences_all = _combine_sentence_lists(
        [method_section_sentences, mechanism_caption_sentences]
    )
    ablation_sentences_all = _combine_sentence_lists(
        [experiment_sentences, conclusion_sentences]
    )
    equation_context_sentences = _combine_sentence_lists(
        [method_section_sentences, experiment_sentences, conclusion_sentences]
    )

    candidates = candidate_map(
        abstract=abstract,
        intro_text=intro_text,
        method_text=method_text,
        experiment_text=experiment_text,
        conclusion_text=conclusion_text,
        data_text=data_text,
        section_sources=section_sources,
        max_chunks_per_section=args.max_chunks_per_section,
        section_sentences={
            "abstract": abstract_sentences,
            "introduction": intro_sentences,
            "method": method_section_sentences,
            "experiment": experiment_sentences,
            "conclusion": conclusion_sentences,
            "data": data_sentences_all,
            "general": general_sentences_all,
        },
    )

    problem_source_sentences = intro_sentences if intro_text else abstract_sentences
    problem_sentences = pick_sentences_by_keywords(
        intro_text or abstract,
        ["we address", "we investigate", "we study", "challenge", "problem", "aim", "objective", "however"],
        limit=4,
        sentences=problem_source_sentences,
    ) or problem_source_sentences[:3]
    task_sentences = pick_sentences_by_keywords(
        "",
        ["task", "predict", "classification", "identify", "detect", "estimate", "evaluate", "diagnos", "screen"],
        limit=5,
        sentences=task_sentences_all,
    ) or [chunk["text"] for chunk in candidates.get("introduction", [])[:3]]
    data_sentences = pick_sentences_by_keywords(
        data_text,
        ["dataset", "datasets", "participants", "patients", "outpatients", "interviews", "corpus", "recordings", "collected"],
        limit=5,
        sentences=data_sentences_all,
    ) or [chunk["text"] for chunk in candidates.get("data", [])[:3]]
    method_sentences = pick_sentences_by_keywords(
        method_text,
        ["we propose", "we present", "we introduce", "framework", "pipeline", "model", "method", "feature", "classifier", "fine-tun", "zero-shot"],
        limit=6,
        sentences=method_section_sentences,
    ) or [chunk["text"] for chunk in candidates.get("method", [])[:4]]
    mechanism_sentences = extract_mechanism_flow_sentences(
        "",
        limit=6,
        sentences=mechanism_sentences_all,
    ) or method_sentences[:4]
    metric_claims = extract_metric_claims(experiment_text, sentences=experiment_sentences)
    result_sentences = metric_claims or pick_sentences_by_keywords(
        experiment_text,
        ["outperform", "improve", "accuracy", "f1", "auc", "auprc", "score", "results show", "achieved"],
        limit=6,
        sentences=experiment_sentences,
    ) or [chunk["text"] for chunk in candidates.get("experiment", [])[:4]]
    ablation_sentences = extract_negative_claims("", limit=6, sentences=ablation_sentences_all)
    limitation_sentences = pick_sentences_by_keywords(
        conclusion_text,
        ["limitation", "future work", "however", "remain", "generaliz", "need", "further"],
        limit=4,
        sentences=conclusion_sentences,
    ) or [chunk["text"] for chunk in candidates.get("conclusion", [])[:3]]

    pack = empty_evidence_pack()
    pack["paper_id"] = record.get("paper_id") or paper_id_for_record(record)
    pack["problem_evidence"] = build_items(problem_sentences, "introduction")
    pack["task_evidence"] = build_items(task_sentences, "task")
    pack["data_evidence"] = build_items(data_sentences, "data")
    pack["method_evidence"] = build_items(method_sentences, "method")
    pack["mechanism_evidence"] = build_items(mechanism_sentences, "method")
    pack["results_evidence"] = build_items(result_sentences, "experiment")
    pack["ablation_evidence"] = build_items(ablation_sentences, "experiment")
    pack["limitations_evidence"] = build_items(limitation_sentences, "conclusion")
    pack["equation_candidates"] = extract_equation_candidates(
        full_text=full_text,
        method_text=method_text,
        experiment_text=experiment_text,
        conclusion_text=conclusion_text,
        equation_context_sentences=equation_context_sentences,
    )
    pack["reference_candidates"] = []
    pack["candidate_chunks"] = candidates
    pack["language_hint"] = language_hint or language_hint_for_text(
        " ".join(part for part in [full_text, abstract] if part)
    )
    pack["section_sources"] = section_sources
    pack["section_extraction_coverage"] = section_extraction_coverage
    pack["pdf_coverage"] = pdf_coverage
    pack["appendix_index"] = appendix_index
    pack["appendix_evidence"] = appendix_evidence
    pack["section_texts"] = {
        key: normalize_whitespace(value)
        for key, value in section_map.items()
        if normalize_whitespace(value)
    }
    pack["figure_captions"] = figure_captions
    pack["table_captions"] = table_captions
    pack["sections"] = [
        {"name": key, "length": len(value), "preview": value[:240]}
        for key, value in section_map.items()
    ]
    pack["quotes"] = []
    pack["extraction_failures"] = extraction_failures
    pack["evidence_quality"] = evidence_quality(pack)

    payload = {
        "status": "ok",
        "script": "extract_evidence.py",
        "paper_id": pack["paper_id"],
        "title": record.get("title", ""),
        "evidence_pack": pack,
        "summary": {
            "paper_type": paper_type,
            "paper_type_rationale": paper_type_rationale,
            "datasets": extract_dataset_candidates(data_text, sentences=data_sentences_all)[:8],
            "metrics": metric_claims[:8],
            "mechanism_signals": mechanism_sentences[:6],
            "ablation_signals": ablation_sentences[:6],
            "equation_candidates": pack["equation_candidates"][:6],
            "section_keys": list(section_map.keys()),
            "language_hint": pack["language_hint"],
            "section_coverage_status": section_extraction_coverage["coverage_status"],
            "fallback_sections": section_extraction_coverage["fallback_sections"],
            "pdf_coverage": pdf_coverage,
            "appendix_evidence_counts": {
                category: len(items)
                for category, items in appendix_evidence.items()
            },
            "pdf_used": False,
            "source_corpus_used": True,
            "candidate_chunk_sections": sorted([key for key, value in candidates.items() if value]),
        },
    }
    emit(payload, args.output)


if __name__ == "__main__":
    main()
