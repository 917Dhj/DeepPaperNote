"""Recall vault paper notes a new note may link to, and check generated wikilinks.

Scripts recall candidates; the model decides which ones are real connections.
Two kinds of candidate reach the synthesis bundle:

- cited: a bibliography entry of this paper matches a vault paper by DOI, arXiv
  ID, or title/alias. An entry matching two different papers is dropped.
- related: the paper's body text (bibliography excluded) mentions at least two distinct `methods`,
  `datasets`, `tasks`, or alias values of a vault paper, or one dataset/task value.

The zh-CN and en notes of one paper share a directory and count as one paper;
the link target prefers the note in the run's output language.
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

from _frontmatter import FrontmatterError, parse_frontmatter
from _note_paths import configured_obsidian_vault
from citation_links import (
    _NONWORD_NONSPACE_RE,
    _candidate_arxiv_ids,
    _candidate_doi,
    _contains_key,
    _contains_normalized_key,
    _frontmatter_fields,
    _h1_title,
    _match_key,
    _normalize_arxiv_id,
    _normalize_doi,
    _safe_text_key,
)
from common import normalize_whitespace

MAX_CITED = 30
# Titles this long are matched with spaces removed, so PDF line-break hyphenation
# ("Instruc- tions") still matches; shorter aliases keep word boundaries.
COMPACT_MATCH_MIN_CHARS = 20
MAX_RELATED = 15
PROPERTY_FIELDS = ("methods", "datasets", "tasks")
LANG_SUFFIX_RE = re.compile(r"\.(zh-CN|en)$")
WIKILINK_RE = re.compile(r"(!?)\[\[([^\[\]\n]+?)\]\]")
_WIKILINK_FULL_RE = re.compile(r"\[\[([^\[\]]+)\]\]")


def _empty(status: str) -> dict[str, Any]:
    return {"status": status, "cited": [], "related": []}


def _link_text(value: str) -> str:
    """`[[target|label]]` -> label, `[[target]]` -> target, plain text unchanged."""
    match = _WIKILINK_FULL_RE.fullmatch(value.strip())
    if match is None:
        return normalize_whitespace(value)
    target, _, label = match.group(1).partition("|")
    return normalize_whitespace(label or target.split("#", 1)[0])


def _as_list(value: object) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value]
    if isinstance(value, str) and value.strip():
        return [value]
    return []


def _read_note(path: Path) -> dict[str, Any] | None:
    try:
        with path.open("r", encoding="utf-8-sig", errors="ignore") as handle:
            text = handle.read(8192)
    except OSError:
        return None
    try:
        fields = parse_frontmatter(text)
    except FrontmatterError:
        # A note with richer YAML than our subset still yields identifiers.
        fields = _frontmatter_fields(text)
    if fields is None:
        return None
    doi = normalize_whitespace(str(fields.get("doi", "") or ""))
    arxiv = normalize_whitespace(str(fields.get("arxiv_id", "") or fields.get("arxiv", "") or ""))
    return {
        "path": path,
        "language": (LANG_SUFFIX_RE.search(path.stem) or [None, ""])[1],
        "title": normalize_whitespace(str(fields.get("title", "") or "")) or _h1_title(text),
        "dois": {_normalize_doi(doi)} - {""} if doi else set(),
        "arxiv_ids": {_normalize_arxiv_id(value) for value in (arxiv, doi)} - {""},
        "aliases": [_link_text(item) for item in _as_list(fields.get("aliases"))],
        **{
            field: [_link_text(item) for item in _as_list(fields.get(field))]
            for field in PROPERTY_FIELDS
        },
    }


def _merge(values: list[str]) -> list[str]:
    seen: dict[str, str] = {}
    for value in values:
        if value and value.casefold() not in seen:
            seen[value.casefold()] = value
    return list(seen.values())


def _build_text_key_matchers(text_keys: list[str]) -> list[tuple[str, tuple[str, ...], str]]:
    matchers: list[tuple[str, tuple[str, ...], str]] = []
    for key in text_keys:
        norm_key = _match_key(key)
        if not norm_key:
            continue
        compact_key = norm_key.replace(" ", "")
        matchers.append(
            (
                norm_key,
                tuple(norm_key.split()),
                compact_key if len(compact_key) >= COMPACT_MATCH_MIN_CHARS else "",
            )
        )
    return matchers


def _build_field_matchers(
    paper: dict[str, Any],
) -> dict[str, list[tuple[str, str, tuple[str, ...]]]]:
    matchers: dict[str, list[tuple[str, str, tuple[str, ...]]]] = {}
    for field in (*PROPERTY_FIELDS, "aliases"):
        entries: list[tuple[str, str, tuple[str, ...]]] = []
        for value in paper.get(field, ()):
            if len(value) < 2:
                continue
            norm_value = _match_key(value)
            if norm_value:
                entries.append((value, norm_value, tuple(norm_value.split())))
        matchers[field] = entries
    return matchers


def _paper_groups(
    base_dir: Path, vault: Path, language: str, own_directory: Path | None
) -> list[dict]:
    md_paths: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(os.fspath(base_dir), followlinks=False):
        current_dir = Path(dirpath)
        if own_directory is not None and current_dir.resolve() == own_directory:
            dirnames.clear()
            continue
        has_md = any(name.endswith(".md") for name in filenames)
        dirnames[:] = [
            d
            for d in dirnames
            if not d.startswith(".") and not (has_md and d == "images")
        ]
        for filename in filenames:
            if filename.endswith(".md"):
                md_paths.append(current_dir / filename)
    md_paths.sort()

    groups: dict[tuple[Path, str], list[dict]] = {}
    for path in md_paths:
        note = _read_note(path)
        if note is None:
            continue
        key = (path.parent, LANG_SUFFIX_RE.sub("", path.stem))
        groups.setdefault(key, []).append(note)

    papers = []
    for (_, base), notes in groups.items():
        chosen = next((note for note in notes if note["language"] == language), notes[0])
        aliases = _merge([alias for note in notes for alias in note["aliases"]])
        text_keys = _merge(
            [
                key
                for value in [base, *(note["title"] for note in notes), *aliases]
                if (key := _safe_text_key(value))
            ]
        )
        paper: dict[str, Any] = {
            "target": chosen["path"].stem,
            "title": chosen["title"],
            "vault_relative_path": chosen["path"].relative_to(vault).as_posix(),
            "dois": set().union(*(note["dois"] for note in notes)),
            "arxiv_ids": set().union(*(note["arxiv_ids"] for note in notes)),
            "aliases": aliases,
            "text_keys": text_keys,
            **{
                field: _merge([value for note in notes for value in note[field]])
                for field in PROPERTY_FIELDS
            },
        }
        paper["_text_key_matchers"] = _build_text_key_matchers(text_keys)
        paper["_field_matchers"] = _build_field_matchers(paper)
        papers.append(paper)
    return papers


def _compact(value: str) -> str:
    return _match_key(value).replace(" ", "")


def _cites_text_key(text: str, compact_text: str, key: str) -> bool:
    if _contains_key(text, key):
        return True
    compact_key = _compact(key)
    return len(compact_key) >= COMPACT_MATCH_MIN_CHARS and compact_key in compact_text


def _cited(papers: list[dict], references: list[dict]) -> list[dict]:
    doi_index: dict[str, list[dict]] = {}
    arxiv_index: dict[str, list[dict]] = {}
    paper_matchers: list[tuple[dict, list[tuple[str, tuple[str, ...], str]]]] = []
    for paper in papers:
        for doi in paper["dois"]:
            doi_index.setdefault(doi, []).append(paper)
        for arxiv_id in paper["arxiv_ids"]:
            arxiv_index.setdefault(arxiv_id, []).append(paper)
        matchers = paper.get("_text_key_matchers")
        if matchers is None:
            matchers = _build_text_key_matchers(paper.get("text_keys", []))
        if matchers:
            paper_matchers.append((paper, matchers))

    cited: dict[str, dict] = {}
    for reference in references:
        if not isinstance(reference, dict):
            continue
        raw = str(reference.get("raw_text", "") or reference.get("display_text", ""))
        display = normalize_whitespace(
            str(reference.get("display_text", ""))
        ) or normalize_whitespace(raw)
        text = normalize_whitespace(f"{raw} {display}")
        doi = _candidate_doi(reference, text)
        arxiv_ids = _candidate_arxiv_ids(reference, text)

        reason = ""
        matches: list[dict] = []
        if doi:
            doi_matches = doi_index.get(doi)
            if doi_matches:
                reason = "doi"
                matches = doi_matches

        if not matches and arxiv_ids:
            seen_ids: set[int] = set()
            arxiv_matches: list[dict] = []
            for aid in arxiv_ids:
                for paper in arxiv_index.get(aid, ()):
                    pid = id(paper)
                    if pid not in seen_ids:
                        seen_ids.add(pid)
                        arxiv_matches.append(paper)
                        if len(arxiv_matches) > 1:
                            break
                if len(arxiv_matches) > 1:
                    break
            if arxiv_matches:
                reason = "arxiv_id"
                matches = arxiv_matches

        if not matches and paper_matchers:
            ref_norm = _match_key(text)
            if ref_norm:
                ref_padded = f" {ref_norm} "
                ref_tokens = set(ref_norm.split())
                ref_has_nonword = bool(_NONWORD_NONSPACE_RE.search(ref_norm))
                compact_text = ref_norm.replace(" ", "")
                title_matches: list[dict] = []
                for paper, matchers in paper_matchers:
                    for norm_key, norm_tokens, compact_key in matchers:
                        if _contains_normalized_key(
                            ref_norm,
                            norm_key,
                            raw_padded=ref_padded,
                            raw_tokens=ref_tokens,
                            raw_has_nonword=ref_has_nonword,
                            needle_tokens=norm_tokens,
                        ) or (compact_key and compact_key in compact_text):
                            title_matches.append(paper)
                            break
                    if len(title_matches) > 1:
                        break
                if title_matches:
                    reason = "title_or_alias"
                    matches = title_matches

        if len(matches) == 1 and matches[0]["target"] not in cited:
            paper = matches[0]
            cited[paper["target"]] = {
                "target": paper["target"],
                "title": paper["title"],
                "vault_relative_path": paper["vault_relative_path"],
                "match_reason": reason,
                "reference": display,
                **{field: paper[field] for field in PROPERTY_FIELDS},
            }
            if len(cited) >= MAX_CITED:
                break
    return list(cited.values())


def _related(papers: list[dict], body_text: str, exclude: set[str]) -> list[dict]:
    body_norm = _match_key(body_text)
    if not body_norm:
        return []
    body_padded = f" {body_norm} "
    body_tokens = set(body_norm.split())
    body_has_nonword = bool(_NONWORD_NONSPACE_RE.search(body_norm))
    needle_cache: dict[str, bool] = {}
    scored = []
    for paper in papers:
        if paper["target"] in exclude:
            continue
        field_matchers = paper.get("_field_matchers")
        if field_matchers is None:
            field_matchers = _build_field_matchers(paper)
        matched: dict[str, list[str]] = {}
        for field in (*PROPERTY_FIELDS, "aliases"):
            hits: list[str] = []
            for value, norm_value, norm_tokens in field_matchers[field]:
                hit = needle_cache.get(norm_value)
                if hit is None:
                    hit = _contains_normalized_key(
                        body_norm,
                        norm_value,
                        raw_padded=body_padded,
                        raw_tokens=body_tokens,
                        raw_has_nonword=body_has_nonword,
                        needle_tokens=norm_tokens,
                    )
                    needle_cache[norm_value] = hit
                if hit:
                    hits.append(value)
            matched[field] = hits
        distinct = {value.casefold() for values in matched.values() for value in values}
        strong = len(matched["datasets"]) + len(matched["tasks"])
        if len(distinct) < 2 and strong < 1:
            continue
        scored.append(
            (
                (-len(distinct), -strong, paper["target"]),
                {
                    "target": paper["target"],
                    "title": paper["title"],
                    "vault_relative_path": paper["vault_relative_path"],
                    "matched_values": matched,
                },
            )
        )
    return [item for _, item in sorted(scored, key=lambda pair: pair[0])[:MAX_RELATED]]


def connection_candidates(
    config: dict[str, Any],
    references: list[dict],
    body_text: str,
    language: str,
    *,
    own_directory: str | Path | None = None,
) -> dict[str, Any]:
    save_mode = str(config.get("save_mode", "")).strip()
    if save_mode == "workspace" or (
        not save_mode and not str(config.get("obsidian_vault", "")).strip()
    ):
        return _empty("workspace")
    try:
        vault = configured_obsidian_vault(config)
    except Exception:
        return _empty("vault_unavailable")
    if vault is None:
        return _empty("vault_unavailable")
    papers_dir = str(config.get("papers_dir", "") or "Research/Papers").strip() or "Research/Papers"
    base_dir = (vault / papers_dir).resolve()
    if not base_dir.is_relative_to(vault):
        return _empty("vault_unavailable")
    if not base_dir.is_dir():
        return _empty("ok")
    own = Path(own_directory).expanduser().resolve() if own_directory else None
    papers = _paper_groups(base_dir, vault, language, own)
    cited = _cited(papers, references or [])
    related = _related(papers, body_text or "", {item["target"] for item in cited})
    return {"status": "ok", "cited": cited, "related": related}


# --- Formal Save -------------------------------------------------------------


def generated_wikilinks(text: str) -> list[str]:
    """Link targets of every non-embed `[[link]]`, without `|label` or `#heading`."""
    targets = []
    for bang, inner in WIKILINK_RE.findall(text):
        if bang:
            continue
        target = inner.split("|", 1)[0].split("#", 1)[0].strip()
        targets.append(target)
    return targets


def _vault_link_keys(vault: Path, *, skip_image_dirs: bool = False) -> set[str]:
    root_str = os.fspath(vault)
    keys: set[str] = set()
    for dirpath, dirnames, filenames in os.walk(root_str, followlinks=False):
        if skip_image_dirs and any(name.endswith(".md") for name in filenames):
            dirnames[:] = [d for d in dirnames if not d.startswith(".") and d != "images"]
        else:
            dirnames[:] = [d for d in dirnames if not d.startswith(".")]
        rel_dir = os.path.relpath(dirpath, root_str)
        if rel_dir == ".":
            prefix = ""
        else:
            prefix = (rel_dir.replace("\\", "/") if os.sep == "\\" else rel_dir) + "/"
        for filename in filenames:
            if filename.startswith("."):
                continue
            name_cf = filename.casefold()
            posix_cf = (prefix + filename).casefold()
            keys.add(name_cf)
            keys.add(posix_cf)
            if filename.endswith(".md"):
                keys.add(name_cf[:-3])
                keys.add(posix_cf[:-3])
    return keys


def unresolved_wikilinks(text: str, vault: Path) -> list[str]:
    """Targets Obsidian would not resolve to an existing vault file."""
    targets = generated_wikilinks(text)
    if not targets:
        return []
    need_image_dirs = any(
        "images/" in folded
        or folded.startswith("images")
        or Path(folded).suffix not in ("", ".md", ".en", ".zh-cn")
        for target in targets
        for folded in (target.casefold().lstrip("/"),)
    )
    keys = _vault_link_keys(vault, skip_image_dirs=not need_image_dirs)
    missing = []
    for target in targets:
        folded = target.casefold().lstrip("/")
        resolved = folded in keys or (
            "/" in folded and any(key.endswith("/" + folded) for key in keys)
        )
        if folded and resolved:
            continue
        if target not in missing:
            missing.append(target)
    return missing
