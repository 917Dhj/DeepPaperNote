"""Keyword heuristics that pick candidate evidence sentences from paper text."""

from __future__ import annotations

import re

from _pdf_text import split_sentences
from common import normalize_title, normalize_whitespace

_SURVEY_TERM_RES = tuple(
    re.compile(rf"(?<![a-z0-9]){re.escape(token)}(?![a-z0-9])")
    for token in (
        "survey",
        "tutorial",
        "overview",
        "systematic review",
        "literature review",
        "scoping review",
        "meta-analysis",
        "meta analysis",
    )
)
_DATASET_CONTEXT_TOKENS = ("dataset", "benchmark", "corpus", "participants", "patients")
_DATASET_CANDIDATE_RE = re.compile(
    r"\b[A-Z][A-Za-z0-9+\-]{2,}(?:[ -][A-Z][A-Za-z0-9+\-]{2,})?\b"
)
_DIGIT_RE = re.compile(r"\d")
_METRIC_TOKENS = (
    "accuracy",
    "f1",
    "auc",
    "auprc",
    "mae",
    "rmse",
    "score",
    "%",
    "outperform",
    "improv",
    "bac",
)
_EXPLICIT_NEGATIVE_TOKENS = (
    "worse",
    "degrade",
    "degraded",
    "drop",
    "dropped",
    "decrease",
    "decreased",
    "unstable",
    "instability",
    "fail",
    "failed",
    "fails",
    "collapse",
    "collapsed",
    "underperform",
    "underperformed",
    "sensitive",
    "sensitivity",
    "trade-off",
    "tradeoff",
    "hurt performance",
    "hurts performance",
)
_ABLATION_TOKENS = (
    "without",
    "w/o",
    "remove",
    "removed",
    "removing",
    "omit",
    "omits",
    "omitted",
    "omitting",
    "ablation",
)
_PERFORMANCE_TOKENS = (
    "accuracy",
    "f1",
    "auc",
    "auprc",
    "mae",
    "rmse",
    "score",
    "performance",
    "%",
    "result",
    "results",
    "training",
    "converge",
    "convergence",
    "stable",
    "stability",
    "baseline",
)
_POSITIVE_ONLY_TOKENS = (
    "outperform",
    "improv",
    "better than",
    "achieve",
    "state-of-the-art",
    "sota",
)
_NEGATIVE_QUALIFIER_TOKENS = ("trade-off", "tradeoff", "sensitive", "stability")
_MECHANISM_ACTION_TOKENS = (
    "encode",
    "encoded",
    "encoding",
    "extract",
    "extracted",
    "project",
    "projected",
    "pool",
    "pooled",
    "fuse",
    "fused",
    "fusion",
    "concat",
    "concatenate",
    "query",
    "queried",
    "align",
    "aligned",
    "compress",
    "compressed",
    "send",
    "sent",
    "feed",
    "fed",
    "generate",
    "generated",
    "predict",
    "predicted",
    "decode",
    "decoded",
    "update",
    "updated",
    "freeze",
    "frozen",
    "fine-tune",
    "finetune",
)
_MECHANISM_FLOW_TOKENS = (
    "input",
    "inputs",
    "output",
    "outputs",
    "token",
    "tokens",
    "feature",
    "features",
    "representation",
    "representations",
    "encoder",
    "decoder",
    "attention",
    "module",
    "modules",
    "llm",
    "language model",
    "query token",
    "cross-attention",
    "projection",
    "state",
    "states",
)


def infer_paper_type(title: str, abstract: str) -> tuple[str, str]:
    lower = f"{title} {abstract}".lower()
    if any(pattern.search(lower) for pattern in _SURVEY_TERM_RES):
        return "survey_or_review", "The paper is an explicit survey, review, tutorial, overview, or meta-analysis."
    if title.strip().lower().startswith("position:"):
        return "position", "The title declares a position paper."
    if any(token in lower for token in ["depression", "anxiety", "mental health", "clinical", "patient", "psychiatric", "psychological", "hospital"]):
        return "human_subjects_empirical", "The paper is closer to an empirical study of human participants."
    if any(token in lower for token in ["semi-structured interview", "focus group", "thematic analysis", "ethnograph", "grounded theory", "qualitative study"]):
        return "qualitative_empirical", "The paper reports qualitative fieldwork or thematic analysis."
    if any(token in lower for token in ["humanities", "theoretical framing", "interpretive", "conceptual analysis", "argument structure", "philosoph"]):
        return "humanities_argument", "The paper emphasizes interpretation or conceptual argument."
    if any(token in lower for token in ["benchmark", "leaderboard", "evaluation suite", "dataset", "corpus"]):
        return "benchmark_or_dataset", "The paper emphasizes benchmark, dataset, or evaluation design."
    if any(token in lower for token in ["we prove", "theorem", "lower bound", "upper bound", "sample complexity"]):
        return "theory", "The paper centers on proved results."
    return "method", "The paper is best treated as a method-focused technical paper."


def extract_dataset_candidates(text: str = "", *, sentences: list[str] | None = None) -> list[str]:
    found: list[str] = []
    seen = set()
    sentence_list = split_sentences(text) if sentences is None else sentences
    for sentence in sentence_list:
        lower = sentence.lower()
        if not any(token in lower for token in _DATASET_CONTEXT_TOKENS):
            continue
        candidates = _DATASET_CANDIDATE_RE.findall(sentence)
        for candidate in candidates:
            norm = candidate.lower()
            if norm in seen:
                continue
            seen.add(norm)
            found.append(candidate)
            if len(found) >= 8:
                return found
    return found


def extract_metric_claims(text: str = "", *, sentences: list[str] | None = None) -> list[str]:
    claims: list[str] = []
    seen = set()
    sentence_list = split_sentences(text) if sentences is None else sentences
    for sentence in sentence_list:
        lower = sentence.lower()
        if not _DIGIT_RE.search(sentence):
            continue
        if not any(token in lower for token in _METRIC_TOKENS):
            continue
        normalized = normalize_whitespace(sentence)
        key = normalize_title(normalized)
        if key in seen:
            continue
        seen.add(key)
        claims.append(normalized)
        if len(claims) >= 8:
            break
    return claims


def extract_negative_claims(
    text: str = "",
    *,
    limit: int = 6,
    sentences: list[str] | None = None,
) -> list[str]:
    claims: list[str] = []
    seen = set()
    sentence_list = split_sentences(text) if sentences is None else sentences

    for sentence in sentence_list:
        normalized = normalize_whitespace(sentence)
        if not normalized:
            continue
        lower = normalized.lower()
        has_explicit_negative = any(token in lower for token in _EXPLICIT_NEGATIVE_TOKENS)
        has_ablation_marker = any(token in lower for token in _ABLATION_TOKENS)
        has_performance_context = any(token in lower for token in _PERFORMANCE_TOKENS) or bool(
            _DIGIT_RE.search(normalized)
        )
        has_positive_only = any(token in lower for token in _POSITIVE_ONLY_TOKENS)

        if not has_explicit_negative:
            if not (has_ablation_marker and has_performance_context):
                continue
            if has_positive_only and not any(
                token in lower for token in _NEGATIVE_QUALIFIER_TOKENS
            ):
                continue

        key = normalize_title(normalized)
        if key in seen:
            continue
        seen.add(key)
        claims.append(normalized)
        if len(claims) >= limit:
            break
    return claims


def extract_mechanism_flow_sentences(
    text: str = "",
    *,
    limit: int = 8,
    sentences: list[str] | None = None,
) -> list[str]:
    claims: list[str] = []
    seen = set()
    sentence_list = split_sentences(text) if sentences is None else sentences

    for sentence in sentence_list:
        normalized = normalize_whitespace(sentence)
        if not normalized:
            continue
        lower = normalized.lower()
        if not any(token in lower for token in _MECHANISM_ACTION_TOKENS):
            continue
        if not any(token in lower for token in _MECHANISM_FLOW_TOKENS):
            continue
        key = normalize_title(normalized)
        if key in seen:
            continue
        seen.add(key)
        claims.append(normalized)
        if len(claims) >= limit:
            break
    return claims


def pick_sentences_by_keywords(
    text: str,
    keywords: list[str],
    *,
    limit: int = 5,
    sentences: list[str] | None = None,
) -> list[str]:
    picked: list[str] = []
    seen = set()
    sentence_list = split_sentences(text) if sentences is None else sentences
    for sentence in sentence_list:
        lower = sentence.lower()
        if not any(keyword in lower for keyword in keywords):
            continue
        normalized = normalize_title(sentence)
        if normalized in seen:
            continue
        seen.add(normalized)
        picked.append(normalize_whitespace(sentence))
        if len(picked) >= limit:
            break
    return picked
