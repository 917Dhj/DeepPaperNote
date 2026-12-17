"""Every script, option, file, and bundle field the agent-facing docs name must exist.

These checks test what the docs point at, not how they are worded.
"""

from __future__ import annotations

import argparse
import functools
import importlib
import inspect
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest
from build_synthesis_bundle import bundle as build_synthesis_bundle

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SKILL_ROOT = PROJECT_ROOT / "skills" / "deeppapernote"
SCRIPTS_DIR = SKILL_ROOT / "scripts"
REFERENCES_DIR = SKILL_ROOT / "references"
DOCS = {
    path.relative_to(PROJECT_ROOT).as_posix(): path
    for path in (SKILL_ROOT / "SKILL.md", *sorted(REFERENCES_DIR.glob("*.md")))
}
EVALS_DIR = PROJECT_ROOT / "evals"
EVAL_DOCS = {
    name: EVALS_DIR / name
    for name in (
        "regression-workflow.md",
        "regression-workflow-zh.md",
        "note-quality-rubric.md",
        "note-evaluator-prompt.md",
    )
}
# Local-only paths that .gitignore keeps out of a fresh checkout.
UNTRACKED_EVAL_PATHS = {"evals/papers"}

SCRIPT_RE = re.compile(r"scripts/([A-Za-z0-9_]+\.py)")
REFERENCE_RE = re.compile(r"references/([A-Za-z0-9_.-]+\.(?:md|yaml))")
OPTION_RE = re.compile(r"(?<![\w-])--[a-z][a-z0-9-]*")
SUBCOMMAND_RE = re.compile(r"scripts/[A-Za-z0-9_]+\.py\s+([a-z][a-z_-]*)\b")
INLINE_CODE_RE = re.compile(r"`([^`\n]+)`")
FENCE_RE = re.compile(r"```[a-z]*\n(.*?)```", re.DOTALL)
BUNDLE_PATH_RE = re.compile(r"^(?:writing_contract|figure_table_manifest)(?:\.[a-z_]+)+$")
EVAL_PATH_RE = re.compile(r"\bevals(?:/[A-Za-z0-9_.-]+)+")
PAPER_ROW_RE = re.compile(r"^\|[^|\n]+\|\s*`([a-z0-9-]+)`\s*\|", re.MULTILINE)

STALE_DOC = """
Run `scripts/plan_figure_table_decisions.py review --decisions X --review-decisions Y`.
```bash
python3 scripts/run_pipeline.py prepare \\
  --workdir run --bogus-flag 1
```
Use `--zotero-mode auto` and `--not-a-flag`.
See `scripts/materialize_figure_asset.py` and `references/workflow.md`.
Read `writing_contract.note_plan_contract.template` and `figure_table_manifest.decisions`.
"""


def code_snippets(text: str) -> list[str]:
    """Return each fenced command, with continuation lines joined, and each inline code span."""
    snippets = []
    for block in FENCE_RE.findall(text):
        snippets.extend(block.replace("\\\n", " ").splitlines())
    snippets.extend(INLINE_CODE_RE.findall(FENCE_RE.sub("", text)))
    return [snippet for snippet in snippets if snippet.strip()]


def _in_process_help(script: str, subcommand: str = "") -> str | None:
    """Inspect a script's argparse builder in-process when available, avoiding subprocesses."""
    try:
        module = importlib.import_module(Path(script).stem)
    except Exception:
        return None
    if subcommand:
        sub_builder = getattr(module, f"{subcommand}_parser", None)
        if callable(sub_builder):
            try:
                sub_parser = sub_builder()
            except TypeError:
                sub_parser = None
            if isinstance(sub_parser, argparse.ArgumentParser):
                return sub_parser.format_help()
    builder = getattr(module, "parser", None) or getattr(module, "build_parser", None)
    if not callable(builder):
        return None
    if subcommand:
        positional = [
            param
            for param in inspect.signature(builder).parameters.values()
            if param.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
        ]
        if positional:
            phases = getattr(module, "PHASES", None)
            if phases is None or subcommand in phases:
                try:
                    built = builder(subcommand)
                except TypeError:
                    built = None
                if isinstance(built, argparse.ArgumentParser):
                    return built.format_help()
        try:
            built = builder()
        except TypeError:
            return None
        if isinstance(built, argparse.ArgumentParser):
            for action in built._actions:
                if isinstance(action, argparse._SubParsersAction):
                    sub_parser = action.choices.get(subcommand)
                    if isinstance(sub_parser, argparse.ArgumentParser):
                        return sub_parser.format_help()
        return None
    try:
        built = builder()
    except TypeError:
        return None
    if isinstance(built, argparse.ArgumentParser):
        return built.format_help()
    return None


@functools.cache
def help_text(script: str, subcommand: str = "") -> str:
    in_process = _in_process_help(script, subcommand)
    if in_process is not None:
        return in_process
    command = [sys.executable, str(SCRIPTS_DIR / script)]
    if subcommand:
        result = subprocess.run([*command, subcommand, "--help"], capture_output=True, text=True)
        if result.returncode == 0:
            return result.stdout
    return subprocess.run([*command, "--help"], capture_output=True, text=True).stdout


@functools.cache
def all_options() -> frozenset[str]:
    options: set[str] = set()
    for path in SCRIPTS_DIR.glob("*.py"):
        source = path.read_text(encoding="utf-8")
        options.update(re.findall(r"[\"'](--[a-z][a-z0-9-]*)[\"']", source))
    return frozenset(options)


@functools.cache
def generated_bundle() -> dict:
    identity = {
        "artifact_type": "canonical_identity",
        "schema_version": 2,
        "paper_id": "paper:doc-references",
        "identity_verdict": "accepted",
        "work_level_identity": {"paper_id": "paper:doc-references"},
        "accepted_metadata": {"paper_id": "paper:doc-references"},
    }
    return build_synthesis_bundle(
        metadata={},
        evidence_wrapper={},
        figures_wrapper={"output_language": "zh-CN", "figure_plan": {}},
        assets_wrapper={},
        source_manifest={"identity_contract": identity},
        figure_decisions_wrapper={"output_language": "zh-CN", "decisions": []},
        output_language="zh-CN",
    )


def missing_scripts(text: str) -> list[str]:
    return sorted({name for name in SCRIPT_RE.findall(text) if not (SCRIPTS_DIR / name).is_file()})


def missing_references(text: str) -> list[str]:
    return sorted(
        {name for name in REFERENCE_RE.findall(text) if not (REFERENCES_DIR / name).is_file()}
    )


def missing_options(text: str) -> list[str]:
    missing = set()
    for snippet in code_snippets(text):
        options = OPTION_RE.findall(snippet)
        if not options:
            continue
        scripts = SCRIPT_RE.findall(snippet)
        if len(scripts) == 1 and (SCRIPTS_DIR / scripts[0]).is_file():
            subcommand = SUBCOMMAND_RE.search(snippet)
            accepted = help_text(scripts[0], subcommand.group(1) if subcommand else "")
            missing.update(f"{scripts[0]} {opt}" for opt in options if opt not in accepted)
        else:
            missing.update(opt for opt in options if opt not in all_options())
    return sorted(missing)


def missing_bundle_fields(text: str) -> list[str]:
    def resolves(dotted: str) -> bool:
        data: object = generated_bundle()
        for part in dotted.split("."):
            if not isinstance(data, dict) or part not in data:
                return False
            data = data[part]
        return True

    named = {span for span in INLINE_CODE_RE.findall(text) if BUNDLE_PATH_RE.match(span)}
    return sorted(path for path in named if not resolves(path))


def missing_eval_paths(text: str) -> list[str]:
    paths = {match.rstrip(".") for match in EVAL_PATH_RE.findall(text)}
    return sorted(
        path for path in paths - UNTRACKED_EVAL_PATHS if not (PROJECT_ROOT / path).exists()
    )


def missing_papers(text: str) -> list[str]:
    """Return paper ids in a paper table that have no expectations entry."""
    return sorted(
        {
            paper
            for paper in PAPER_ROW_RE.findall(text)
            if not (EVALS_DIR / "expectations" / f"{paper}.json").is_file()
        }
    )


def inline_code(text: str) -> set[str]:
    return set(INLINE_CODE_RE.findall(FENCE_RE.sub("", text)))


def test_checks_catch_stale_pointers() -> None:
    assert missing_scripts(STALE_DOC) == ["materialize_figure_asset.py"]
    assert missing_references(STALE_DOC) == ["workflow.md"]
    assert missing_options(STALE_DOC) == [
        "--not-a-flag",
        "plan_figure_table_decisions.py --review-decisions",
        "run_pipeline.py --bogus-flag",
    ]
    assert missing_bundle_fields(STALE_DOC) == ["figure_table_manifest.decisions"]


def test_eval_checks_catch_stale_pointers() -> None:
    stale = """
See `evals/paper-corpus.md`, `evals/papers/`, and `evals/old-rubric.md`.
| primary | `arxiv-sam` | method |
| spare | `arxiv-missing` | gone |
"""
    assert missing_eval_paths(stale) == ["evals/old-rubric.md"]
    assert missing_papers(stale) == ["arxiv-missing"]


@pytest.mark.parametrize("doc", sorted(DOCS))
def test_doc_points_only_at_things_that_exist(doc: str) -> None:
    text = DOCS[doc].read_text(encoding="utf-8")

    assert missing_scripts(text) == []
    assert missing_references(text) == []
    assert missing_options(text) == []
    assert missing_bundle_fields(text) == []


def test_every_reference_file_has_a_pointer() -> None:
    pointed = set()
    for path in DOCS.values():
        pointed.update(REFERENCE_RE.findall(path.read_text(encoding="utf-8")))

    orphans = [path.name for path in REFERENCES_DIR.glob("*.md") if path.name not in pointed]
    assert sorted(orphans) == []


@pytest.mark.parametrize("doc", sorted(EVAL_DOCS))
def test_eval_doc_points_only_at_things_that_exist(doc: str) -> None:
    text = EVAL_DOCS[doc].read_text(encoding="utf-8")

    assert missing_scripts(text) == []
    assert missing_options(text) == []
    assert missing_eval_paths(text) == []
    assert missing_papers(text) == []


def test_regression_workflow_translation_names_the_same_things() -> None:
    """The translation keeps every file, field, value, and paper id the canonical doc names."""
    canonical = inline_code(EVAL_DOCS["regression-workflow.md"].read_text(encoding="utf-8"))
    translation = inline_code(EVAL_DOCS["regression-workflow-zh.md"].read_text(encoding="utf-8"))

    assert canonical - translation == {"evals/regression-workflow-zh.md"}
    assert translation - canonical == {"evals/regression-workflow.md"}


def test_rubric_json_template_parses_and_matches_its_version() -> None:
    text = EVAL_DOCS["note-quality-rubric.md"].read_text(encoding="utf-8")
    title_version = re.search(r"^# .*Rubric (v\d+)$", text, re.MULTILINE)
    template = re.search(r"```json\n(.*?)```", text, re.DOTALL)

    assert title_version and template
    assert json.loads(template.group(1))["rubric_version"] == title_version.group(1)


def _rubric_dimensions(text: str) -> list[tuple[str, int]]:
    """Each scored dimension's heading number and weight, in document order."""
    return [
        (number, int(weight))
        for number, weight in re.findall(r"^### D(\d+)\..*?\n\nWeight: (\d+)$", text, re.MULTILINE | re.DOTALL)
    ]


def test_rubric_weights_sum_to_100_and_match_the_json_scores() -> None:
    text = EVAL_DOCS["note-quality-rubric.md"].read_text(encoding="utf-8")
    dimensions = _rubric_dimensions(text)
    template = json.loads(re.search(r"```json\n(.*?)```", text, re.DOTALL).group(1))

    assert [number for number, _ in dimensions] == [str(n) for n in range(1, len(dimensions) + 1)]
    assert sum(weight for _, weight in dimensions) == 100
    for note in ("note_a", "note_b"):
        assert len(template[note]["scores"]) == len(dimensions)
        assert len(template[note]["hard_gates"]) == len(re.findall(r"^### H\d+\.", text, re.MULTILINE))


def test_rubric_paper_type_table_lists_every_type() -> None:
    from type_profiles import TYPE_KEYS

    text = EVAL_DOCS["note-quality-rubric.md"].read_text(encoding="utf-8")
    section = text.split("## Paper Type", 1)[1].split("\n## ", 1)[0]

    rows = re.findall(r"^\| `([a-z_]+)` \|", section, re.MULTILINE)
    assert rows[0] == "paper_type"
    assert rows[1:] == list(TYPE_KEYS)


def test_in_process_help_covers_parsers_and_falls_back_cleanly() -> None:
    assert "--output" in (_in_process_help("lint_note.py") or "")
    assert "--decisions" in (_in_process_help("plan_figure_table_decisions.py", "review") or "")
    assert "--admission" in (_in_process_help("run_pipeline.py", "prepare") or "")
    assert _in_process_help("run_state.py", "status") is None
    assert "--workdir" in help_text("run_state.py", "status")
