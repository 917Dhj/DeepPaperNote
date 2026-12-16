"""Read the paper library: domains, papers with their tag status, anomalies, and the convention.

Read-only. `references/file-contract.md` describes the output.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import date
from pathlib import Path

import domains_file
from wiki_vault import (
    DOMAINS_RELATIVE_PATH,
    MEMORY_RELATIVE_PATH,
    TAG_PREFIX,
    domain_tag,
    h1_title,
    is_paper_folder,
    locate,
    parse_frontmatter,
    sha256_bytes,
    split_frontmatter,
    tags_from_fields,
)

EXCERPT_CHARS = 400
TAG_SEVERITY = ("ok", "mismatch", "multiple", "missing", "no_frontmatter")
ABSTRACT_HEADINGS = {"摘要", "abstract"}
HEADING_RE = re.compile(r"^#{1,6}[ \t]+.*$", flags=re.MULTILINE)
ABSTRACT_HEADING_RE = re.compile(
    r"^#{1,6}[ \t]+[^\S\r\n]*(?:摘要|[Aa][Bb][Ss][Tt][Rr][Aa][Cc][Tt])[^\S\r\n]*$",
    flags=re.MULTILINE,
)
IMAGE_RE = re.compile(r"!\[\[[^\]]*\]\]|!\[[^\]]*\]\([^)]*\)")
BULLET_RE = re.compile(r"^[-*+][ \t]+\S")
MEMORY_SECTIONS = {
    "我的研究方向": "directions", "my research directions": "directions",
    "不太关心的": "not_focus", "not my focus": "not_focus",
}


def preferred_note(notes: list[Path], language: str) -> Path | None:
    suffix = f".{language}.md"
    return next((note for note in notes if note.name.endswith(suffix)), notes[0] if notes else None)


def _clean_excerpt(text: str) -> str:
    cleaned = IMAGE_RE.sub(" ", text) if "!" in text else text
    return " ".join(cleaned.split())[:EXCERPT_CHARS]


def excerpt(body: str) -> str:
    """The Abstract section when the note has one, else the body after the H1."""
    match = ABSTRACT_HEADING_RE.search(body)
    if match is not None:
        next_heading = HEADING_RE.search(body, match.end())
        chosen = body[match.end() : next_heading.start() if next_heading else len(body)]
        if chosen:
            return _clean_excerpt(chosen)
    first_heading = HEADING_RE.search(body)
    if first_heading is None:
        return _clean_excerpt(body)
    if first_heading.end() == len(body):
        return _clean_excerpt(body[: first_heading.start()])
    parts: list[str] = []
    length = 0
    pos = first_heading.end()
    for heading in HEADING_RE.finditer(body, pos):
        chunk = body[pos : heading.start()]
        if chunk:
            cleaned = IMAGE_RE.sub(" ", chunk) if "!" in chunk else chunk
            words = " ".join(cleaned.split())
            if words:
                parts.append(words)
                length += len(words) + 1
                if length > EXCERPT_CHARS:
                    break
        pos = heading.end()
    else:
        tail = body[pos:]
        if tail:
            cleaned = IMAGE_RE.sub(" ", tail) if "!" in tail else tail
            words = " ".join(cleaned.split())
            if words:
                parts.append(words)
    return " ".join(parts)[:EXCERPT_CHARS]


def tag_status(tags: list[str] | None, domain: str) -> str:
    if tags is None:
        return "no_frontmatter"
    papers = [tag for tag in tags if tag.startswith(TAG_PREFIX)]
    if not papers:
        return "missing"
    if len(papers) > 1:
        return "multiple"
    return "ok" if papers[0] == domain_tag(domain) else "mismatch"


def _dir_has_md(path: str) -> bool:
    for _dirpath, _dirs, names in os.walk(path):
        for name in names:
            if name.endswith(".md"):
                return True
    return False


def _find_md_paths(base_dir: str, rel_prefix: str) -> list[str]:
    found: list[str] = []
    strip_len = len(base_dir) if base_dir.endswith(os.sep) else len(base_dir) + 1
    replace_sep = os.sep != "/"
    for dirpath, _dirs, names in os.walk(base_dir):
        sub_rel = dirpath[strip_len:]
        if sub_rel and replace_sep:
            sub_rel = sub_rel.replace(os.sep, "/")
        for name in names:
            if name.endswith(".md"):
                rel = f"{sub_rel}/{name}" if sub_rel else name
                found.append(f"{rel_prefix}/{rel}")
    found.sort()
    return found


def read_paper(
    folder: Path,
    domain: str,
    language: str,
    anomalies: list[dict],
    root: Path,
    *,
    file_cache: dict[str, bytes] | None = None,
) -> dict:
    folder_str = str(folder)
    folder_name = folder.name
    paper_id = f"{domain}/{folder_name}" if domain else folder_name

    top_md: list[tuple[str, str]] = []
    subdirs: list[tuple[str, str]] = []
    has_sidecar = False
    sidecar_path = ""
    with os.scandir(folder_str) as entries:
        for entry in entries:
            name = entry.name
            if name == ".deeppapernote.json":
                if entry.is_file():
                    has_sidecar = True
                    sidecar_path = entry.path
                continue
            if name.startswith("."):
                continue
            if name.endswith(".md") and entry.is_file():
                top_md.append((name, entry.path))
            elif entry.is_dir():
                subdirs.append((name, entry.path))

    if len(top_md) > 1:
        top_md.sort()
    if len(subdirs) > 1:
        subdirs.sort()

    note_entries: list[tuple[str, str]] = [(name, path) for name, path in top_md]
    subdir_has_direct_md: dict[str, bool] = {}
    for sub_name, sub_path in subdirs:
        if sub_name == "images":
            continue
        sub_md: list[tuple[str, str]] = []
        with os.scandir(sub_path) as sub_entries:
            for entry in sub_entries:
                name = entry.name
                if not name.startswith(".") and name.endswith(".md") and entry.is_file():
                    sub_md.append((name, entry.path))
        if sub_md:
            if len(sub_md) > 1:
                sub_md.sort()
            subdir_has_direct_md[sub_name] = True
            for name, path in sub_md:
                note_entries.append((f"{sub_name}/{name}", path))
        else:
            subdir_has_direct_md[sub_name] = False

    sidecar_title = ""
    if has_sidecar:
        try:
            with open(sidecar_path, "rb") as stream:
                sidecar_title = str(json.loads(stream.read().decode("utf-8"))["title"])
        except (OSError, ValueError, KeyError, TypeError):
            pass

    statuses, papers_tags, title, text_excerpt = [], [], "", ""
    suffix = f".{language}.md"
    main_rel = next(
        (rel for rel, _ in note_entries if rel.rsplit("/", 1)[-1].endswith(suffix)),
        note_entries[0][0] if note_entries else None,
    )
    for note_rel, note_path in note_entries:
        with open(note_path, "rb") as stream:
            raw = stream.read()
        if file_cache is not None:
            file_cache[note_path] = raw
        text = raw.decode("utf-8", errors="replace")
        block, body = split_frontmatter(text)
        fields = parse_frontmatter(block) if block is not None else None
        tags = tags_from_fields(fields)
        statuses.append(tag_status(tags, domain))
        for tag in tags or []:
            if tag.startswith(TAG_PREFIX) and tag not in papers_tags:
                papers_tags.append(tag)
        if note_rel == main_rel:
            title = str((fields or {}).get("title") or "").strip() or h1_title(body)
            text_excerpt = excerpt(body)

    for sub_name, sub_path in subdirs:
        relative = f"{paper_id}/{sub_name}"
        if sub_name == "images":
            for index_rel in _find_md_paths(sub_path, relative):
                anomalies.append({
                    "kind": "images_index",
                    "path": index_rel,
                    "detail": "a note inside the paper's images folder",
                })
        elif subdir_has_direct_md.get(sub_name) or _dir_has_md(sub_path):
            anomalies.append({
                "kind": "nested_folder",
                "path": relative,
                "detail": "a subfolder holding notes; flatten moves its files up",
            })

    return {
        "id": paper_id,
        "domain": domain,
        "folder": folder_name,
        "title": sidecar_title.strip() or title or folder_name.replace("_", " "),
        "notes": [rel for rel, _ in note_entries],
        "has_sidecar": has_sidecar,
        "pdf_only": not note_entries,
        "tag_status": max(statuses, key=TAG_SEVERITY.index) if statuses else "no_note",
        "papers_tags": papers_tags,
        "excerpt": text_excerpt,
    }


def read_memory(path: Path, *, file_cache: dict[str, bytes] | None = None) -> dict:
    result = {"exists": path.is_file(), "directions": [], "not_focus": []}
    if not result["exists"]:
        return result
    raw = path.read_bytes()
    if file_cache is not None:
        file_cache[str(path)] = raw
    text = raw.decode("utf-8", errors="replace")
    section = None
    for line in split_frontmatter(text)[1].split("\n"):
        if line.startswith("## "):
            section = MEMORY_SECTIONS.get(line[3:].strip().lower())
        elif line.startswith("#"):
            section = None
        elif section and BULLET_RE.match(line):
            result[section].append(line[1:].strip())
    return result


def scan(vault: Path, papers_dir: str, language: str, *, file_cache: dict[str, bytes] | None = None) -> dict:
    root = vault / papers_dir
    convention_path = vault / DOMAINS_RELATIVE_PATH
    convention_bytes: bytes | None = None
    if convention_path.is_file():
        convention_bytes = convention_path.read_bytes()
        if file_cache is not None:
            file_cache[str(convention_path)] = convention_bytes
        convention = domains_file.parse(convention_bytes.decode("utf-8", errors="replace"))["domains"]
    else:
        convention = {}
    domains, papers, anomalies = [], [], []
    if root.is_dir():
        with os.scandir(root) as root_entries:
            children = sorted(
                (entry for entry in root_entries if not entry.name.startswith(".")),
                key=lambda entry: entry.name,
            )
    else:
        children = []
    for child in children:
        relative = child.name
        if child.is_file():
            anomalies.append({"kind": "loose_file", "path": relative, "detail": "a file directly in the papers root"})
        elif is_paper_folder(Path(child.path)):
            anomalies.append({"kind": "paper_at_root", "path": relative,
                              "detail": "a paper folder outside any domain"})
            papers.append(read_paper(Path(child.path), "", language, anomalies, root, file_cache=file_cache))
        else:
            count = 0
            with os.scandir(child.path) as domain_entries:
                entries = sorted(
                    (entry for entry in domain_entries if not entry.name.startswith(".")),
                    key=lambda entry: entry.name,
                )
            for entry in entries:
                if entry.is_file():
                    anomalies.append({"kind": "loose_file", "path": f"{child.name}/{entry.name}",
                                      "detail": "a file directly in a domain folder"})
                else:
                    count += 1
                    papers.append(
                        read_paper(Path(entry.path), child.name, language, anomalies, root, file_cache=file_cache)
                    )
            domains.append({"name": child.name, "paper_count": count, "in_convention": child.name in convention})
    return {
        "domains_file": {
            "path": str(convention_path),
            "exists": convention_bytes is not None,
            "sha256": sha256_bytes(convention_bytes) if convention_bytes is not None else "",
            "domains": convention,
        },
        "research_memory": read_memory(vault / MEMORY_RELATIVE_PATH, file_cache=file_cache),
        "domains": domains,
        "papers": papers,
        "anomalies": anomalies,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vault", default="")
    parser.add_argument("--papers-dir", default="")
    parser.add_argument("--output", default="", help="Write the JSON here instead of stdout.")
    args = parser.parse_args()
    located = locate(vault=args.vault, papers_dir=args.papers_dir)
    payload = {**located, "today": date.today().isoformat()}
    if located["status"] == "ok":
        payload.update(scan(Path(located["vault"]), located["papers_dir"], located["language"]))
    if args.output:
        Path(args.output).write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"status": payload["status"], "output": args.output}))
    else:
        sys.stdout.write(json.dumps(payload, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
