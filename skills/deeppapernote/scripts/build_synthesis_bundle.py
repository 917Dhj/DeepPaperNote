#!/usr/bin/env python3
"""Assemble a model-facing synthesis bundle from deterministic DeepPaperNote artifacts."""

from __future__ import annotations

import argparse
from copy import deepcopy
from pathlib import Path

from _final_quality import QUALITY_CHECKS, QUALITY_REVIEW_SCHEMA_VERSION
from _identity import canonical_identity_acceptance_error
from common import (
    maybe_load_json_record,
    normalize_whitespace,
    runtime_config,
)
from contracts import (
    NOTE_PLAN_TYPE_FIELDS,
    NOTE_PLAN_OPTIONAL_LIST_FIELDS,
    NOTE_PLAN_OPTIONAL_STRING_FIELDS,
    NOTE_PLAN_REQUIRED_FIELDS,
    PAPER_TYPE_VALUES,
    paper_type_contracts,
    writing_contract_rules,
)
from localization import normalize_output_language, require_artifact_output_language
from glossary_terms import body_text_from_raw_sections, glossary_terms
from research_memory import read_research_memory
from vault_connections import connection_candidates


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__ or "build synthesis bundle")
    p.add_argument("--metadata", required=True, help="Metadata JSON path or string.")
    p.add_argument("--evidence", required=True, help="Evidence JSON path or string.")
    p.add_argument("--figures", default="", help="Figure plan JSON path or string.")
    p.add_argument("--assets", default="", help="PDF assets JSON path or string.")
    p.add_argument("--source-manifest", required=True, help="Source manifest JSON path or string.")
    p.add_argument(
        "--figure-decisions",
        required=True,
        help="Figure/table decision JSON path or string.",
    )
    p.add_argument("--language", default="", help="Run Override for output language: en or zh-CN.")
    p.add_argument(
        "--admission",
        default="",
        help="Save Target Admission JSON; its directory is excluded from connection recall.",
    )
    p.add_argument("--output", default="", help="Output JSON path.")
    return p


def load_record(value: str) -> dict:
    return maybe_load_json_record(value) or {}


def admitted_target_directory(value: str) -> str:
    """The admitted note directory, so the paper never recalls its own notes."""
    admission = load_record(value) if value else {}
    return str(admission.get("target_directory", "") or "") if isinstance(admission, dict) else ""


def recalled_connections(
    evidence_pack: dict,
    source_manifest: dict,
    config: dict,
    language: str,
    own_directory: str,
    *,
    body_text: str | None = None,
) -> dict:
    references = evidence_pack.get("reference_candidates", []) or []
    try:
        resolved_body = (
            body_text
            if body_text is not None
            else body_text_from_raw_sections(source_manifest.get("raw_sections_path"))
        )
        return connection_candidates(
            config,
            references if isinstance(references, list) else [],
            # Body only: a dataset named just in the bibliography is not shared work.
            resolved_body,
            language,
            own_directory=own_directory or None,
        )
    except Exception:
        return {"status": "vault_unavailable", "cited": [], "related": []}


def figure_quality_summary(assets_wrapper: dict) -> dict[str, int]:
    summary = {"usable": 0, "review": 0, "reject": 0, "unknown": 0}
    for item in assets_wrapper.get("figure_assets", []) or []:
        if not isinstance(item, dict):
            summary["unknown"] += 1
            continue
        quality_signals = item.get("quality_signals", {})
        if not isinstance(quality_signals, dict):
            summary["unknown"] += 1
            continue
        status = normalize_whitespace(str(quality_signals.get("visual_quality_status", ""))).lower()
        if status == "needs_review":
            status = "review"
        if status not in summary:
            status = "unknown"
        summary[status] += 1
    return summary


def truncation_warnings(source_coverage: dict, asset_coverage: dict) -> list[str]:
    warnings: list[str] = []
    if source_coverage.get("text_truncated") or source_coverage.get("truncated_due_to_page_limit"):
        warnings.append("source_text_truncated")
    if asset_coverage.get("truncated_due_to_asset_page_limit"):
        warnings.append("asset_page_limit")
    return warnings


def coverage_summary(
    evidence_pack: dict,
    metadata: dict | None = None,
    assets_wrapper: dict | None = None,
    source_manifest: dict | None = None,
) -> dict:
    metadata = metadata or {}
    assets_wrapper = assets_wrapper or {}
    source_manifest = source_manifest or {}
    pdf_coverage = evidence_pack.get("pdf_coverage", {}) or {}
    asset_coverage = assets_wrapper.get("asset_coverage", {}) or {}
    source_coverage = (
        source_manifest.get("coverage", {})
        if isinstance(source_manifest.get("coverage"), dict)
        else {}
    )
    if not source_coverage and isinstance(source_manifest.get("pdf"), dict):
        pdf = source_manifest.get("pdf", {})
        source_coverage = {
            "total_pages": pdf.get("total_pages"),
            "text_max_pages": pdf.get("text_max_pages"),
            "text_pages_extracted": pdf.get("text_pages_extracted"),
            "text_truncated": pdf.get("text_truncated"),
        }
    return {
        "language_hint": source_manifest.get("language_hint")
        or evidence_pack.get("language_hint", "unknown"),
        "section_extraction_coverage": evidence_pack.get("section_extraction_coverage", {}) or {},
        "pdf_coverage": pdf_coverage,
        "source_coverage": source_coverage,
        "source_manifest": {
            "raw_sections_path": source_manifest.get("raw_sections_path", ""),
            "full_text_md_path": source_manifest.get("full_text_md_path", ""),
            "section_count": len(source_manifest.get("sections", []) or []),
            "page_count": len(source_manifest.get("pages", []) or []),
            "text_hash_sha256": source_manifest.get("text_hash_sha256", ""),
        },
        "appendix_evidence_counts": appendix_evidence_counts(evidence_pack),
        "extraction_failures": evidence_pack.get("extraction_failures", []) or [],
        "asset_coverage": asset_coverage if isinstance(asset_coverage, dict) else {},
        "figure_quality_summary": figure_quality_summary(assets_wrapper),
        "truncation_warnings": truncation_warnings(
            source_coverage if isinstance(source_coverage, dict) else {},
            asset_coverage if isinstance(asset_coverage, dict) else {},
        ),
        "identity_confidence": metadata.get("identity_confidence", ""),
        "identity_confidence_reasons": metadata.get("identity_confidence_reasons", []) or [],
    }


def appendix_evidence_counts(evidence_pack: dict) -> dict[str, int]:
    appendix_evidence = evidence_pack.get("appendix_evidence", {}) or {}
    if not isinstance(appendix_evidence, dict):
        return {}
    return {
        normalize_whitespace(str(category)): len(items)
        for category, items in appendix_evidence.items()
        if isinstance(items, list)
    }


def source_index(source_manifest: dict) -> dict:
    if not isinstance(source_manifest, dict):
        return {}
    return {
        "raw_sections_path": source_manifest.get("raw_sections_path", ""),
        "full_text_md_path": source_manifest.get("full_text_md_path", ""),
        "sections": source_manifest.get("sections", []) or [],
        "pages": source_manifest.get("pages", []) or [],
        "captions": source_manifest.get("captions", {}) or {},
        "math_index": source_manifest.get("math_index", []) or [],
        "appendix_index": source_manifest.get("appendix_index", {}) or {},
        "language_hint": source_manifest.get("language_hint", "unknown"),
        "text_hash_sha256": source_manifest.get("text_hash_sha256", ""),
    }


def identity_contract_summary(metadata: dict, source_manifest: dict) -> dict:
    contract = {}
    if isinstance(source_manifest.get("identity_contract"), dict):
        contract = source_manifest.get("identity_contract", {})
    elif isinstance(metadata.get("identity_contract"), dict):
        contract = metadata.get("identity_contract", {})
    if not isinstance(contract, dict) or not contract:
        return {}
    return {
        "artifact_type": contract.get("artifact_type", ""),
        "schema_version": contract.get("schema_version", 1),
        "paper_id": contract.get("paper_id", ""),
        "identity_verdict": contract.get("identity_verdict", ""),
        "work_level_identity": deepcopy(contract.get("work_level_identity", {}) or {}),
        "source_manifestation": deepcopy(contract.get("source_manifestation", {}) or {}),
        "accepted_metadata": deepcopy(contract.get("accepted_metadata", {}) or {}),
        "bound_sources": deepcopy(contract.get("bound_sources", []) or []),
        "field_provenance": deepcopy(contract.get("field_provenance", {}) or {}),
        "selected_identity_evidence": deepcopy(
            contract.get("selected_identity_evidence", []) or []
        ),
        "equivalence_decision": deepcopy(contract.get("equivalence_decision", {}) or {}),
        "warnings": deepcopy(contract.get("warnings", []) or []),
        "repair_trace_path": contract.get("repair_trace_path", ""),
        "provenance": deepcopy(contract.get("provenance", {}) or {}),
    }


def accepted_bundle_metadata(metadata: dict, identity_contract: dict) -> dict:
    if not identity_contract:
        raise ValueError("synthesis requires an accepted canonical identity contract")
    error = canonical_identity_acceptance_error(identity_contract)
    if error:
        raise ValueError(f"synthesis requires an accepted canonical identity: {error}")
    accepted = deepcopy(identity_contract.get("accepted_metadata", {}) or {})
    work_identity = identity_contract.get("work_level_identity", {}) or {}
    if not accepted:
        accepted = deepcopy(work_identity)
    for key, value in work_identity.items():
        if value not in ("", None, [], {}):
            accepted[key] = deepcopy(value)
    return accepted


def figure_table_manifest(
    figure_decisions_wrapper: dict,
    source_manifest: dict,
    figure_plan: dict,
    figures_path: str,
    assets_path: str,
) -> dict:
    """Point at the figure artifacts; decisions change during Visual Review, so read them live."""
    captions = (
        source_manifest.get("captions", {})
        if isinstance(source_manifest.get("captions"), dict)
        else {}
    )
    decisions_path = (
        figure_decisions_wrapper.get("decisions_path", "")
        if isinstance(figure_decisions_wrapper, dict)
        else ""
    )
    planned_items = (
        len(figure_plan.get("figures", []) or []) if isinstance(figure_plan, dict) else 0
    )
    return {
        "decisions_path": decisions_path,
        "figures_path": figures_path,
        "assets_path": assets_path,
        "caption_counts": {
            "figures": len(captions.get("figures", []) or []),
            "tables": len(captions.get("tables", []) or []),
        },
        "planned_items": planned_items,
        "requires_full_decision_table": True,
    }


def note_plan_template(rules: dict) -> dict:
    """Give the plan's shape with every value empty, so an unfilled template fails the gates."""
    empty = {"string": "", "array": []}
    template: dict = {"output_language": rules["language"]}
    for field in NOTE_PLAN_REQUIRED_FIELDS:
        template[field] = deepcopy(empty[rules["note_plan_field_types"][field]])
    claim_fields = rules["analysis_coverage_contract"]["central_claim_fields"]
    claim_types = rules["analysis_coverage_contract"]["central_claim_field_types"]
    template["central_claims"] = [
        {field: deepcopy(empty[claim_types[field]]) for field in claim_fields}
    ]
    for field in NOTE_PLAN_OPTIONAL_STRING_FIELDS:
        template[field] = ""
    for field in NOTE_PLAN_OPTIONAL_LIST_FIELDS:
        template[field] = []
    for field, field_type in NOTE_PLAN_TYPE_FIELDS.items():
        template[field] = {"string": "", "array": [], "object": {}}[field_type]
    focus_field = rules["note_plan_depth_requirements"]["required_section_focus_fields"][0]
    # One entry per middle section of the chosen paper_type, then limitations.
    template["section_plan"] = [
        {"section": section, focus_field: "", "subsections": [], "evidence_sources": []}
        for section in ("", rules["limitations_section"])
    ]
    return template


def compact_writing_contract(language: str | None = None) -> dict:
    rules = writing_contract_rules(language)
    depth_requirements = dict(rules["note_plan_depth_requirements"])
    depth_requirements["required_section_focus_fields"] = list(
        depth_requirements["required_section_focus_fields"]
    )
    depth_requirements["generic_focus_phrases"] = list(
        depth_requirements["generic_focus_phrases"]
    )
    usable_insert_candidate = dict(rules["usable_insert_candidate"])
    usable_insert_candidate["kinds"] = list(usable_insert_candidate["kinds"])
    visual_review_contract = deepcopy(rules["visual_review_contract"])
    for field in (
        "review_fields",
        "review_status_values",
        "review_evidence_fields",
        "repairable_failure_reasons",
        "terminal_failure_reasons",
    ):
        visual_review_contract[field] = list(visual_review_contract[field])
    analysis_coverage = deepcopy(rules["analysis_coverage_contract"])
    analysis_coverage["central_claim_fields"] = list(
        analysis_coverage["central_claim_fields"]
    )
    analysis_coverage["required_plan_fields"] = list(
        analysis_coverage["required_plan_fields"]
    )
    contract = {
        "language": rules["language"],
        "contract_role": "manifest_quality_contract",
        "canonical_source": (
            "SKILL.md defines the workflow; scripts/contracts.py defines "
            "machine-checkable contract data."
        ),
        "section_order": {
            "head": list(rules["fixed_head_sections"]),
            "middle": rules["type_structure_contract"]["middle_sections_source"],
            "tail": list(rules["fixed_tail_sections"]),
        },
        "core_info_fields": list(rules["core_info_fields"]),
        "figure_labels": dict(rules["figure_labels"]),
        "note_plan_contract": {
            "required_fields": ["output_language", *NOTE_PLAN_REQUIRED_FIELDS],
            "optional_fields": [*NOTE_PLAN_OPTIONAL_STRING_FIELDS, *NOTE_PLAN_OPTIONAL_LIST_FIELDS],
            "type_fields": dict(NOTE_PLAN_TYPE_FIELDS),
            "field_types": {
                "output_language": "string",
                **dict(rules["note_plan_field_types"]),
            },
            "required_field_checks": deepcopy(
                rules["note_plan_required_field_checks"]
            ),
            "artifact_preference": "short_json_planning_file",
            "grounding_field": "section_plan[*].evidence_sources",
            "analysis_coverage_field": "central_claims[*]",
            "template": note_plan_template(rules),
        },
        "paper_type_selection": {
            "source_of_truth": "note_plan.paper_type",
            "suggested_paper_type_role": "none",
            "allowed_paper_types": list(PAPER_TYPE_VALUES),
        },
        "contracts_by_paper_type": paper_type_contracts(rules["language"]),
        "type_structure_contract": {
            "plan_fields": list(rules["type_structure_contract"]["plan_fields"]),
            "core_answer_forms": deepcopy(list(rules["type_structure_contract"]["core_answer_forms"])),
            "secondary_question_limit": rules["type_structure_contract"]["secondary_question_limit"],
            "workflow_step_range": list(rules["type_structure_contract"]["workflow_step_range"]),
            "weak_evidence_rule": rules["type_structure_contract"]["weak_evidence_rule"],
            "weak_evidence_callout": rules["weak_evidence_callout"],
            "not_reported_phrase": rules["not_reported_phrase"],
        },
        "grounding_contract": {
            "source_of_truth": "source_manifest",
            "source_index_source_of_truth": "source_manifest",
            "truncation_source_of_truth": "source_manifest.coverage_or_pdf",
            "partial_reading_acceptance_owner": "note_plan_or_grounding",
            "accepted_reference_forms": list(
                rules["allowed_grounding_reference_forms"]
            ),
            "required_sections": [
                rules["type_structure_contract"]["middle_sections_source"],
                rules["limitations_section"],
            ],
            "note_plan_depth_requirements": depth_requirements,
            "excluded_model_input_fields": list(
                rules["excluded_model_input_fields"]
            ),
            "reject_old_references": list(rules["old_bundle_reference_prefixes"]),
            "lint_command": (
                "scripts/lint_grounding.py --note-plan ... "
                "--source-manifest ... --bundle-json ... --figure-decisions ... --output ..."
            ),
        },
        "figure_table_contract": {
            "placeholder_first": True,
            "visual_quality_gate": "fail_closed",
            "decision_table_required": True,
            "decision_values": list(rules["figure_decision_values"]),
            "usable_insert_candidate": usable_insert_candidate,
            "allowed_usable_placeholder_reasons": list(
                rules["allowed_usable_placeholder_reasons"]
            ),
            "manual_visual_review_required_statuses": list(
                rules["manual_visual_review_required_statuses"]
            ),
            "automatic_fail_closed_visual_statuses": list(
                rules["automatic_fail_closed_visual_statuses"]
            ),
            "manual_review_claim_requires_image_inspection": True,
            "visual_review": visual_review_contract,
        },
        "analysis_coverage_contract": analysis_coverage,
        "takeaways_contract": {
            **rules["takeaways_contract"],
            "plan_fields": list(rules["takeaways_contract"]["plan_fields"]),
            "subsections": list(rules["takeaways_contract"]["subsections"]),
        },
        "connections_contract": {
            key: list(value) if isinstance(value, tuple) else deepcopy(value)
            for key, value in rules["connections_contract"].items()
        },
        "storyline_contract": {
            **rules["storyline_contract"],
            "sentences": list(rules["storyline_contract"]["sentences"]),
        },
        "my_notes_contract": dict(rules["my_notes_contract"]),
        "frontmatter_contract": {
            key: list(value) if isinstance(value, tuple) else value
            for key, value in rules["frontmatter_contract"].items()
        },
        "final_quality_gate": {
            "schema_version": QUALITY_REVIEW_SCHEMA_VERSION,
            "checks": list(QUALITY_CHECKS),
            "reference": "references/final-quality-review.md",
            "reviewed_bytes": "raw_sha256",
            "max_revisions": 2,
            "record_command": "scripts/write_obsidian_note.py --record-final-quality-review",
            "save_requires": [
                "--content-file", "--plan-file", "--final-quality-review",
                "--final-readability-review",
            ],
        },
    }
    abstract_contract = rules.get("abstract_contract")
    if abstract_contract:
        contract["abstract_contract"] = deepcopy(abstract_contract)
    return contract


def bundle(
    metadata: dict,
    evidence_wrapper: dict,
    figures_wrapper: dict,
    assets_wrapper: dict,
    source_manifest: dict | None = None,
    figure_decisions_wrapper: dict | None = None,
    output_language: str | None = None,
    figures_path: str = "",
    assets_path: str = "",
    own_directory: str = "",
) -> dict:
    evidence_pack = (
        evidence_wrapper.get("evidence_pack", {})
        if isinstance(evidence_wrapper.get("evidence_pack"), dict)
        else {}
    )
    figure_plan = (
        figures_wrapper.get("figure_plan", {})
        if isinstance(figures_wrapper.get("figure_plan"), dict)
        else {}
    )
    source_manifest = source_manifest or {}
    figure_decisions_wrapper = figure_decisions_wrapper or {}
    config = runtime_config(cli_overrides={"output_language": output_language or ""})
    resolved_output_language = normalize_output_language(config["output_language"])
    require_artifact_output_language(
        figures_wrapper,
        "Figure Plan",
        resolved_output_language,
    )
    require_artifact_output_language(
        figure_decisions_wrapper,
        "Figure/Table Decisions",
        resolved_output_language,
    )
    identity_contract = identity_contract_summary(metadata, source_manifest)
    canonical_metadata = accepted_bundle_metadata(metadata, identity_contract)
    body_text = body_text_from_raw_sections(source_manifest.get("raw_sections_path"))

    return {
        "status": "ok",
        "script": "build_synthesis_bundle.py",
        "output_language": resolved_output_language,
        "paper_id": identity_contract.get("paper_id")
        or canonical_metadata.get("paper_id")
        or evidence_wrapper.get("paper_id", ""),
        "title": canonical_metadata.get("title") or evidence_wrapper.get("title", ""),
        "identity_contract": identity_contract,
        "metadata": {
            "title": canonical_metadata.get("title", ""),
            "translated_title": canonical_metadata.get("translated_title", ""),
            "authors": canonical_metadata.get("authors", []),
            "affiliations": canonical_metadata.get("affiliations", []),
            "year": canonical_metadata.get("year", ""),
            "venue": canonical_metadata.get("venue", ""),
            "doi": canonical_metadata.get("doi", ""),
            "source_url": canonical_metadata.get("source_url", ""),
            "abstract": canonical_metadata.get("abstract", ""),
            "arxiv_id": canonical_metadata.get("arxiv_id", ""),
            "zotero_key": canonical_metadata.get("zotero_key", ""),
            "metadata_sources": canonical_metadata.get("metadata_sources", []),
            "identity_confidence": canonical_metadata.get("identity_confidence", ""),
            "identity_confidence_reasons": canonical_metadata.get(
                "identity_confidence_reasons", []
            )
            or [],
        },
        "evidence_quality": evidence_pack.get("evidence_quality", "unknown"),
        "coverage": coverage_summary(
            evidence_pack,
            canonical_metadata,
            assets_wrapper,
            source_manifest,
        ),
        "source_manifest": {
            "paper_id": source_manifest.get("paper_id", ""),
            "title": source_manifest.get("title", ""),
            "source_kind": source_manifest.get("source_kind", ""),
            "raw_sections_path": source_manifest.get("raw_sections_path", ""),
            "full_text_md_path": source_manifest.get("full_text_md_path", ""),
            "pdf": source_manifest.get("pdf", {}) or {},
            "coverage": source_manifest.get("coverage", {}) or {},
        },
        "source_index": source_index(source_manifest),
        "connection_candidates": recalled_connections(
            evidence_pack,
            source_manifest,
            config,
            resolved_output_language,
            own_directory,
            body_text=body_text,
        ),
        "glossary_terms": glossary_terms(config, body_text),
        "research_memory": read_research_memory(config, resolved_output_language),
        "figure_table_manifest": figure_table_manifest(
            figure_decisions_wrapper,
            source_manifest,
            figure_plan,
            figures_path,
            assets_path,
        ),
        "writing_contract": compact_writing_contract(resolved_output_language),
    }


def resolved_file_path(value: str | None) -> str:
    path = Path(value).expanduser() if value else None
    return str(path.resolve()) if path is not None and path.is_file() else ""


def main() -> None:
    from common import emit

    args = parser().parse_args()
    metadata = load_record(args.metadata)
    evidence = load_record(args.evidence)
    figures = load_record(args.figures) if args.figures else {}
    assets = load_record(args.assets) if args.assets else {}
    source_manifest = load_record(args.source_manifest) if args.source_manifest else {}
    figure_decisions = load_record(args.figure_decisions) if args.figure_decisions else {}
    if args.figure_decisions and isinstance(figure_decisions, dict):
        decision_path = Path(args.figure_decisions).expanduser()
        if decision_path.exists():
            figure_decisions.setdefault("decisions_path", str(decision_path.resolve()))
    emit(
        bundle(
            metadata,
            evidence,
            figures,
            assets,
            source_manifest,
            figure_decisions,
            args.language,
            figures_path=resolved_file_path(args.figures),
            assets_path=resolved_file_path(args.assets),
            own_directory=admitted_target_directory(args.admission),
        ),
        args.output,
    )


if __name__ == "__main__":
    main()
