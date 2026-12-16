from __future__ import annotations

import json
import sys
from pathlib import Path

import check_environment
import pytest


def run_environment_check(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    local_api: dict,
) -> dict:
    output = tmp_path / "environment.json"
    monkeypatch.setattr(check_environment, "probe_zotero_local_api", lambda: dict(local_api))
    monkeypatch.setattr(check_environment, "find_obsidian_candidates", lambda: [])
    monkeypatch.setattr(check_environment, "find_local_zotero_hints", lambda: [])
    monkeypatch.setattr(
        check_environment,
        "runtime_config",
        lambda: {
            "obsidian_vault": "",
            "papers_dir": "Research/Papers",
            "output_dir": "tmp/DeepPaperNote",
            "workspace_output_dir": "DeepPaperNote_output",
        },
    )
    monkeypatch.setattr(sys, "argv", ["check_environment.py", "--output", str(output)])
    check_environment.main()
    return json.loads(output.read_text(encoding="utf-8"))


def test_environment_reports_available_zotero_local_api(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    payload = run_environment_check(
        tmp_path,
        monkeypatch,
        {
            "status": "available",
            "reachable": True,
            "ready": True,
            "base_url": "http://127.0.0.1:23119/api",
            "api_version": "3",
            "schema_version": "37",
        },
    )

    assert payload["status"] == "ok"
    assert payload["tool_role"] == "maintenance"
    assert payload["zotero"]["local_api_available"] is True
    assert payload["zotero"]["local_api_status"] == "available"
    assert payload["zotero"]["local_api_version"] == "3"
    assert payload["zotero"]["local_api_schema_version"] == "37"
    assert payload["zotero"]["local_api"]["base_url"].startswith("http://127.0.0.1")
    assert payload["zotero"]["mcp_available_from_script"] is False
    assert payload["zotero"]["session_integration_checked_by_script"] is False


@pytest.mark.parametrize(
    ("status", "error_code"),
    [
        ("unavailable", "zotero_not_running"),
        ("disabled", "zotero_api_disabled"),
        ("incompatible", "zotero_unsupported_version"),
    ],
)
def test_environment_keeps_full_report_when_zotero_is_not_ready(
    status: str,
    error_code: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    payload = run_environment_check(
        tmp_path,
        monkeypatch,
        {
            "status": status,
            "reachable": status != "unavailable",
            "ready": False,
            "base_url": "http://127.0.0.1:23119/api",
            "api_version": "",
            "schema_version": "",
            "error": {
                "code": error_code,
                "message": "fixture error",
                "retryable": status == "unavailable",
            },
        },
    )

    assert payload["status"] == "ok"
    assert payload["workspace_fallback"]["available"] is True
    assert payload["zotero"]["local_api_available"] is False
    assert payload["zotero"]["local_api_status"] == status
    assert payload["zotero"]["local_api"]["error"]["code"] == error_code


def test_find_obsidian_candidates_finds_named_and_dot_obsidian_vaults_and_prunes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    docs = tmp_path / "Documents"
    desktop = tmp_path / "Desktop"

    named_vault = docs / "MyVault"
    named_vault.mkdir(parents=True)
    dot_obsidian_vault = docs / "ResearchNotes"
    (dot_obsidian_vault / ".obsidian").mkdir(parents=True)
    depth3_vault = docs / "a" / "b" / "ObsidianNotes"
    depth3_vault.mkdir(parents=True)
    too_deep_vault = docs / "a" / "b" / "c" / "DeepVault"
    too_deep_vault.mkdir(parents=True)

    (docs / ".hidden" / "HiddenVault").mkdir(parents=True)
    (docs / ".git" / "GitVault").mkdir(parents=True)
    (docs / "node_modules" / "ModuleVault").mkdir(parents=True)
    (docs / ".venv" / "VenvVault").mkdir(parents=True)
    (docs / "venv" / "Venv2Vault").mkdir(parents=True)
    (docs / "build" / "BuildVault").mkdir(parents=True)
    (docs / "dist" / "DistVault").mkdir(parents=True)
    (docs / "__pycache__" / "CacheVault").mkdir(parents=True)
    (docs / "Library" / "LibVault").mkdir(parents=True)

    desktop_vault = desktop / "DesktopObsidian"
    desktop_vault.mkdir(parents=True)

    candidates = check_environment.find_obsidian_candidates()

    assert candidates == [
        str(named_vault.resolve()),
        str(dot_obsidian_vault.resolve()),
        str(depth3_vault.resolve()),
        str(desktop_vault.resolve()),
    ]


def test_find_obsidian_candidates_caps_results_at_eight(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    docs = tmp_path / "Documents"
    for index in range(10):
        (docs / f"Vault_{index:02d}").mkdir(parents=True)

    candidates = check_environment.find_obsidian_candidates()

    assert len(candidates) == 8
