from __future__ import annotations

import json
import re
from pathlib import Path

from _final_quality import QUALITY_CHECKS, QUALITY_REVIEW_SCHEMA_VERSION
from build_synthesis_bundle import bundle as build_synthesis_bundle
from contracts import (
    NOTE_PLAN_LIST_FIELDS,
    NOTE_PLAN_OPTIONAL_LIST_FIELDS,
    NOTE_PLAN_OPTIONAL_STRING_FIELDS,
    NOTE_PLAN_REQUIRED_FIELDS,
    NOTE_PLAN_STRING_FIELDS,
    NOTE_PLAN_TYPE_FIELDS,
    PAPER_TYPE_VALUES,
    WRITING_CONTRACT_RULES,
    note_required_sections,
    writing_contract_rules,
)
from type_profiles import middle_sections
import lint_note
from lint_grounding import validate_central_claims, validate_note_plan
from lint_note import inspect_central_claims_plan, inspect_note_plan
from plan_figure_table_decisions import DECISION_VALUES, INSERTABLE_KINDS

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SKILL_ROOT = PROJECT_ROOT / "skills" / "deeppapernote"
NOTE_PLAN_REFERENCE_DOCS = (
    "evidence-first.md",
    "final-writing.md",
    "note-quality.md",
)
NOTE_PLAN_PROTOCOL_RE = re.compile(
    r"<note>\.plan\.json|\*_note_plan\.json|scripts/lint_(?:note|grounding)\.py|<note_plan>"
)
REFERENCE_ROUTING_DOCS = (
    "skills/deeppapernote/SKILL.md",
)
PDF_CONTRACT_DOCS = (
    "skills/deeppapernote/SKILL.md",
    "README.md",
    "README.zh-CN.md",
)
PDF_FAIL_CLOSED_BANNED_PHRASES = (
    "clearly labeled degraded",
    "degraded note",
    "provisional rather than finished",
    "abstract only, as the weakest fallback",
    "trustworthy full-text substitute",
)
PDF_FAIL_CLOSED_NEGATIONS = (
    "do not",
    "does not",
    "must not",
    "rather than",
    "instead of",
)


def bundle(**kwargs: object) -> dict:
    if not kwargs.get("figures_wrapper"):
        kwargs["figures_wrapper"] = {"output_language": "zh-CN", "figure_plan": {}}
    if not kwargs.get("figure_decisions_wrapper"):
        kwargs["figure_decisions_wrapper"] = {"output_language": "zh-CN", "decisions": []}
    elif "output_language" not in kwargs["figure_decisions_wrapper"]:
        kwargs["figure_decisions_wrapper"] = {
            "output_language": "zh-CN",
            **kwargs["figure_decisions_wrapper"],
        }
    source_manifest = dict(kwargs.pop("source_manifest", {}) or {})
    source_manifest["identity_contract"] = {
        "artifact_type": "canonical_identity",
        "schema_version": 2,
        "paper_id": "paper:contract-test",
        "identity_verdict": "accepted",
        "work_level_identity": {"paper_id": "paper:contract-test"},
        "accepted_metadata": {"paper_id": "paper:contract-test"},
    }
    return build_synthesis_bundle(source_manifest=source_manifest, **kwargs)


def test_codex_adapter_stays_thin() -> None:
    adapter = (SKILL_ROOT / "agents" / "openai.yaml").read_text(encoding="utf-8")
    keys = [line.split(":", 1)[0].strip() for line in adapter.splitlines() if line.strip()]
    prompt = next(line for line in adapter.splitlines() if "default_prompt:" in line)

    assert keys == ["interface", "display_name", "short_description", "default_prompt"]
    assert "$deeppapernote" in prompt and len(prompt) < 160


def test_antigravity_plugin_manifest_is_valid_and_synced() -> None:
    allowed_keys = {
        "$schema",
        "name",
        "displayName",
        "description",
        "version",
        "disabled",
        "logo",
        "suggestedPrompts",
        "skills",
        "author",
        "homepage",
        "repository",
        "license",
        "keywords",
        "extensions",
    }
    agy_manifest = json.loads(
        (PROJECT_ROOT / ".antigravity-plugin" / "plugin.json").read_text(encoding="utf-8")
    )
    claude_manifest = json.loads(
        (PROJECT_ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8")
    )
    codex_manifest = json.loads(
        (PROJECT_ROOT / ".codex-plugin" / "plugin.json").read_text(encoding="utf-8")
    )

    assert set(agy_manifest).issubset(allowed_keys)
    assert re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", agy_manifest["name"])
    assert agy_manifest["name"] == claude_manifest["name"] == codex_manifest["name"]
    assert agy_manifest["version"] == claude_manifest["version"] == codex_manifest["version"]

    logo_rel = agy_manifest["logo"]
    assert not logo_rel.startswith(("/", "http://", "https://"))
    logo_path = PROJECT_ROOT / logo_rel
    assert logo_path.is_file()
    assert logo_path.suffix.lower() in {".svg", ".png", ".jpg", ".jpeg", ".webp"}

    prompts = agy_manifest["suggestedPrompts"]
    assert isinstance(prompts, list) and 1 <= len(prompts) <= 3
    assert all(isinstance(item, str) and item.strip() for item in prompts)

    for skill_dir in sorted((PROJECT_ROOT / "skills").iterdir()):
        skill_md = skill_dir / "SKILL.md"
        if not skill_md.is_file():
            continue
        frontmatter = skill_md.read_text(encoding="utf-8").split("---", 2)[1]
        match = re.search(r"^name:\s*(\S+)\s*$", frontmatter, re.MULTILINE)
        assert match and match.group(1) == skill_dir.name


def note_quality_structural_sections() -> tuple[str, ...]:
    text = (SKILL_ROOT / "references" / "note-quality.md").read_text(encoding="utf-8")
    start = text.index("The note should usually include:")
    end = text.index("For non-trivial papers", start)
    sections: list[str] = []
    for line in text[start:end].splitlines():
        line = line.strip()
        if line.startswith("- `") and line.endswith("`"):
            sections.append(line.removeprefix("- `").removesuffix("`"))
    return tuple(sections)


def pdf_contract_docs() -> dict[str, str]:
    docs = {
        doc_name: (PROJECT_ROOT / doc_name).read_text(encoding="utf-8")
        for doc_name in PDF_CONTRACT_DOCS
    }
    docs.update(
        {
            f"skills/deeppapernote/references/{path.name}": path.read_text(encoding="utf-8")
            for path in sorted((SKILL_ROOT / "references").glob("*.md"))
        }
    )
    return docs


def allows_banned_pdf_fallback(text: str, phrase: str) -> bool:
    start = text.find(phrase)
    while start != -1:
        context = text[max(0, start - 80) : start]
        if not any(negation in context for negation in PDF_FAIL_CLOSED_NEGATIONS):
            return True
        start = text.find(phrase, start + len(phrase))
    return False


def test_lint_required_sections_use_canonical_contract() -> None:
    lint_note.configure_output_language("zh-CN")
    for paper_type in PAPER_TYPE_VALUES:
        lint_note.configure_paper_type(paper_type)
        assert lint_note.REQUIRED_SECTIONS == note_required_sections("zh-CN", paper_type)


def test_bundle_section_order_uses_canonical_contract() -> None:
    synthesis = bundle(metadata={}, evidence_wrapper={}, figures_wrapper={}, assets_wrapper={})
    order = synthesis["writing_contract"]["section_order"]
    fixed = note_required_sections("zh-CN", "")

    assert tuple(order["head"]) + tuple(order["tail"]) == fixed
    assert order["middle"] == "contracts_by_paper_type[note_plan.paper_type].middle_sections"


def test_bundle_paper_type_contracts_use_canonical_enum() -> None:
    synthesis = bundle(
        metadata={},
        evidence_wrapper={"summary": {"paper_type": "benchmark_or_dataset"}},
        figures_wrapper={},
        assets_wrapper={},
    )
    writing_contract = synthesis["writing_contract"]

    assert tuple(writing_contract["contracts_by_paper_type"]) == PAPER_TYPE_VALUES
    assert (
        tuple(writing_contract["paper_type_selection"]["allowed_paper_types"])
        == PAPER_TYPE_VALUES
    )
    assert writing_contract["paper_type_selection"]["source_of_truth"] == "note_plan.paper_type"
    assert writing_contract["paper_type_selection"]["suggested_paper_type_role"] == "none"


def test_bundle_paper_type_contracts_expose_exact_section_profiles() -> None:
    synthesis = bundle(metadata={}, evidence_wrapper={}, figures_wrapper={}, assets_wrapper={})
    contracts = synthesis["writing_contract"]["contracts_by_paper_type"]

    for paper_type in PAPER_TYPE_VALUES:
        typed_contract = contracts[paper_type]
        names = tuple(item["section"] for item in typed_contract["middle_sections"])
        assert names == middle_sections(paper_type, "zh-CN")
        assert typed_contract["core_questions"]


def test_bundle_exposes_exact_note_plan_types_and_grounding_command() -> None:
    writing_contract = bundle(
        metadata={}, evidence_wrapper={}, figures_wrapper={}, assets_wrapper={}
    )["writing_contract"]
    note_plan_contract = writing_contract["note_plan_contract"]

    assert note_plan_contract["field_types"] == {
        "output_language": "string",
        **{field: "string" for field in NOTE_PLAN_STRING_FIELDS},
        **{field: "array" for field in NOTE_PLAN_LIST_FIELDS},
    }
    assert note_plan_contract["required_field_checks"] == {
        "string": {"non_empty": True},
        "array": {"non_empty": True},
    }
    analysis_contract = writing_contract["analysis_coverage_contract"]
    assert analysis_contract["central_claim_field_types"] == {
        "claim": "string",
        "supporting_evidence": "array",
        "what_it_actually_proves": "string",
        "what_it_does_not_prove": "string",
    }
    assert analysis_contract["central_claim_required_field_checks"] == (
        note_plan_contract["required_field_checks"]
    )
    assert writing_contract["grounding_contract"]["lint_command"] == (
        "scripts/lint_grounding.py --note-plan ... "
        "--source-manifest ... --bundle-json ... --figure-decisions ... --output ..."
    )


def test_note_plan_validators_consume_required_field_checks(
    tmp_path: Path, monkeypatch
) -> None:
    plan = {
        **{field: "" for field in NOTE_PLAN_STRING_FIELDS},
        **{field: [] for field in NOTE_PLAN_LIST_FIELDS},
    }
    plan_path = tmp_path / "note.plan.json"
    plan_path.write_text(json.dumps(plan), encoding="utf-8")

    _, lint_issues = inspect_note_plan(plan_path)
    grounding_issues = validate_note_plan(plan, {})
    assert any(issue.endswith("_empty") for issue in lint_issues)
    assert any(issue["code"] == "note_plan_required_field_empty" for issue in grounding_issues)

    monkeypatch.setitem(
        WRITING_CONTRACT_RULES,
        "note_plan_required_field_checks",
        {"string": {"non_empty": False}, "array": {"non_empty": False}},
    )
    _, lint_issues = inspect_note_plan(plan_path)
    grounding_issues = validate_note_plan(plan, {})
    assert not any(issue.endswith("_empty") for issue in lint_issues)
    assert not any(
        issue["code"] == "note_plan_required_field_empty" for issue in grounding_issues
    )


def test_central_claim_validators_consume_analysis_contract(monkeypatch) -> None:
    analysis_contract = WRITING_CONTRACT_RULES["analysis_coverage_contract"]
    monkeypatch.setitem(
        analysis_contract,
        "central_claim_fields",
        (*analysis_contract["central_claim_fields"], "new_required_field"),
    )
    monkeypatch.setitem(
        analysis_contract,
        "central_claim_field_types",
        {
            "claim": "string",
            "supporting_evidence": "array",
            "what_it_actually_proves": "string",
            "what_it_does_not_prove": "string",
            "new_required_field": "string",
        },
    )
    monkeypatch.setitem(
        analysis_contract,
        "central_claim_required_field_checks",
        {"string": {"non_empty": True}, "array": {"non_empty": True}},
    )
    claim = {
        "claim": "claim",
        "supporting_evidence": [{"section_id": "sec:result"}],
        "what_it_actually_proves": "supported result",
        "what_it_does_not_prove": "bounded result",
    }

    lint_issues = inspect_central_claims_plan([claim])
    grounding_issues = validate_central_claims(
        {"central_claims": [claim]}, {"sec:result"}, 1
    )
    assert "planning_central_claims_new_required_field_missing" in lint_issues
    assert any(
        issue["code"] == "central_claim_required_field_missing"
        and issue["field"] == "new_required_field"
        for issue in grounding_issues
    )


def test_bundle_exposes_depth_and_figure_decision_contracts_without_old_inputs() -> None:
    synthesis = bundle(
        metadata={},
        evidence_wrapper={"evidence_pack": {"section_texts": {"method": "legacy"}}},
        figures_wrapper={},
        assets_wrapper={},
        source_manifest={"raw_sections_path": "/tmp/raw_sections.jsonl"},
        figure_decisions_wrapper={"decisions": []},
    )
    writing_contract = synthesis["writing_contract"]

    for old_key in WRITING_CONTRACT_RULES["excluded_model_input_fields"]:
        assert old_key not in synthesis
    assert writing_contract["grounding_contract"]["excluded_model_input_fields"] == list(
        WRITING_CONTRACT_RULES["excluded_model_input_fields"]
    )
    assert (
        writing_contract["grounding_contract"]["note_plan_depth_requirements"][
            "required_section_focus_min_chars"
        ]
        >= 20
    )
    assert writing_contract["figure_table_contract"]["usable_insert_candidate"] == {
        "kinds": ["figure", "table"],
        "visual_quality_status": "usable_candidate",
        "requires_source_image_path": True,
    }
    assert "materialization_blocked" in writing_contract["figure_table_contract"][
        "allowed_usable_placeholder_reasons"
    ]
    assert writing_contract["analysis_coverage_contract"]["central_claim_fields"] == [
        "claim",
        "supporting_evidence",
        "what_it_actually_proves",
        "what_it_does_not_prove",
    ]


def test_figure_decision_script_consumes_canonical_contract() -> None:
    decision_script = (
        SKILL_ROOT / "scripts" / "plan_figure_table_decisions.py"
    ).read_text(encoding="utf-8")

    assert DECISION_VALUES == set(WRITING_CONTRACT_RULES["figure_decision_values"])
    assert "dropped" in DECISION_VALUES
    assert "dropped" in WRITING_CONTRACT_RULES["visual_review_contract"]["review_status_values"]
    assert "dropped" not in WRITING_CONTRACT_RULES["allowed_usable_placeholder_reasons"]
    assert INSERTABLE_KINDS == set(
        WRITING_CONTRACT_RULES["usable_insert_candidate"]["kinds"]
    )
    assert "from contracts import WRITING_CONTRACT_RULES" in decision_script
    assert 'DECISION_VALUES = {"insert"' not in decision_script
    assert 'INSERTABLE_KINDS = {"figure"' not in decision_script


def test_bundle_exposes_complete_canonical_figure_contract() -> None:
    figure_contract = bundle(
        metadata={}, evidence_wrapper={}, figures_wrapper={}, assets_wrapper={}
    )["writing_contract"]["figure_table_contract"]
    visual_review = dict(WRITING_CONTRACT_RULES["visual_review_contract"])
    for field in (
        "review_fields",
        "review_status_values",
        "review_evidence_fields",
        "repairable_failure_reasons",
        "terminal_failure_reasons",
    ):
        visual_review[field] = list(visual_review[field])

    assert figure_contract == {
        "placeholder_first": True,
        "visual_quality_gate": "fail_closed",
        "decision_table_required": True,
        "decision_values": list(WRITING_CONTRACT_RULES["figure_decision_values"]),
        "usable_insert_candidate": {
            "kinds": list(
                WRITING_CONTRACT_RULES["usable_insert_candidate"]["kinds"]
            ),
            "visual_quality_status": WRITING_CONTRACT_RULES[
                "usable_insert_candidate"
            ]["visual_quality_status"],
            "requires_source_image_path": WRITING_CONTRACT_RULES[
                "usable_insert_candidate"
            ]["requires_source_image_path"],
        },
        "allowed_usable_placeholder_reasons": list(
            WRITING_CONTRACT_RULES["allowed_usable_placeholder_reasons"]
        ),
        "manual_visual_review_required_statuses": list(
            WRITING_CONTRACT_RULES["manual_visual_review_required_statuses"]
        ),
        "automatic_fail_closed_visual_statuses": list(
            WRITING_CONTRACT_RULES["automatic_fail_closed_visual_statuses"]
        ),
        "manual_review_claim_requires_image_inspection": True,
        "visual_review": visual_review,
    }


def test_figure_protocol_docs_keep_single_owners() -> None:
    skill = (SKILL_ROOT / "SKILL.md").read_text(encoding="utf-8")
    references = SKILL_ROOT / "references"
    placement = (references / "figure-placement.md").read_text(encoding="utf-8")
    final_writing = (references / "final-writing.md").read_text(encoding="utf-8")

    # Each owner keeps its part: the contract owns decision values, obsidian-format owns
    # rendering, write_obsidian_note.py owns materialization.
    for doc, tokens in (
        (skill, ("needs_visual_quality_check", "relative_markdown_embed")),
        (placement, ("relative_markdown_embed", "> [!figure]", "write_obsidian_note.py --figure-decisions")),
        (final_writing, ("relative_markdown_embed", "> [!figure]", "write_obsidian_note.py")),
    ):
        for token in tokens:
            assert token not in doc


def test_note_quality_structural_sections_match_canonical_contract() -> None:
    assert note_quality_structural_sections() == note_required_sections("zh-CN", "")


def test_formal_save_policy_stays_out_of_obsidian_format() -> None:
    skill_text = (SKILL_ROOT / "SKILL.md").read_text(encoding="utf-8")
    obsidian_format_text = (SKILL_ROOT / "references" / "obsidian-format.md").read_text(
        encoding="utf-8"
    )

    assert "Formal Save states:" not in obsidian_format_text
    assert "After such a refusal" not in skill_text
    for policy_phrase in ("permission escalation", "workspace fallback", "explicit user consent"):
        assert policy_phrase not in obsidian_format_text


def test_bundle_routes_to_the_final_quality_gate_contract() -> None:
    contract = bundle(metadata={}, evidence_wrapper={}, assets_wrapper={})["writing_contract"]
    gate = contract["final_quality_gate"]
    assert gate["checks"] == list(QUALITY_CHECKS)
    assert gate["schema_version"] == QUALITY_REVIEW_SCHEMA_VERSION == 4
    assert gate["max_revisions"] == 2
    assert gate["reviewed_bytes"] == "raw_sha256"
    reference = (SKILL_ROOT / gate["reference"]).read_text(encoding="utf-8")
    skill = (SKILL_ROOT / "SKILL.md").read_text(encoding="utf-8")
    assert gate["reference"] in skill
    assert gate["record_command"] in reference
    for argument in gate["save_requires"]:
        assert argument in reference
        assert argument in skill


def test_topic_references_keep_separate_note_plan_responsibilities() -> None:
    writing_and_rubric = [
        (SKILL_ROOT / "references" / doc_name).read_text(encoding="utf-8")
        for doc_name in ("final-writing.md", "note-quality.md")
    ]

    for text in writing_and_rubric:
        assert NOTE_PLAN_PROTOCOL_RE.search(text) is None


def test_normal_execution_docs_do_not_force_broad_reference_reads() -> None:
    for doc_name in REFERENCE_ROUTING_DOCS:
        text = (PROJECT_ROOT / doc_name).read_text(encoding="utf-8")

        assert "Read [references/" not in text
        assert "Use [references/" not in text


def test_core_info_references_list_every_contract_field() -> None:
    final_writing_text = (PROJECT_ROOT / "skills" / "deeppapernote" / "references" / "final-writing.md").read_text(
        encoding="utf-8"
    )
    obsidian_format_text = (PROJECT_ROOT / "skills" / "deeppapernote" / "references" / "obsidian-format.md").read_text(
        encoding="utf-8"
    )

    for text in (final_writing_text, obsidian_format_text):
        for field in writing_contract_rules("zh-CN")["core_info_fields"]:
            assert f"`{field}`" in text


def test_evidence_first_is_only_note_plan_json_example() -> None:
    json_examples: dict[str, list[str]] = {}
    for doc_name in NOTE_PLAN_REFERENCE_DOCS:
        text = (SKILL_ROOT / "references" / doc_name).read_text(encoding="utf-8")
        matches = re.findall(r"```json\n(.*?)\n```", text, flags=re.DOTALL)
        if matches:
            json_examples[doc_name] = matches

    assert tuple(json_examples) == ("evidence-first.md",)
    assert len(json_examples["evidence-first.md"]) == 1


def test_evidence_first_note_plan_example_matches_lint_contract() -> None:
    text = (SKILL_ROOT / "references" / "evidence-first.md").read_text(
        encoding="utf-8"
    )
    match = re.search(r"Recommended shape:\n\n```json\n(.*?)\n```", text, flags=re.DOTALL)

    assert match is not None
    example = json.loads(match.group(1))

    assert tuple(example.keys()) == (
        "output_language", *NOTE_PLAN_REQUIRED_FIELDS, *NOTE_PLAN_OPTIONAL_STRING_FIELDS,
        *NOTE_PLAN_OPTIONAL_LIST_FIELDS, *NOTE_PLAN_TYPE_FIELDS,
    )
    assert example["output_language"] == "zh-CN"
    assert all(isinstance(example[field], str) for field in NOTE_PLAN_STRING_FIELDS)
    assert all(isinstance(example[field], list) for field in NOTE_PLAN_LIST_FIELDS)
    assert example["paper_type"] in PAPER_TYPE_VALUES
    assert example["section_plan"]


def test_pdf_contract_docs_do_not_allow_degraded_finished_notes() -> None:
    offending: list[str] = []
    for doc_name, text in pdf_contract_docs().items():
        normalized = text.lower()
        for phrase in PDF_FAIL_CLOSED_BANNED_PHRASES:
            if allows_banned_pdf_fallback(normalized, phrase):
                offending.append(f"{doc_name}: {phrase}")

    assert offending == []


def test_pdf_contract_banned_phrase_matcher_catches_allowed_fallbacks() -> None:
    for phrase in PDF_FAIL_CLOSED_BANNED_PHRASES:
        assert allows_banned_pdf_fallback(f"you may produce a {phrase}.", phrase)

    assert not allows_banned_pdf_fallback(
        "ask for OCR or a better source rather than finishing a degraded note.",
        "degraded note",
    )


