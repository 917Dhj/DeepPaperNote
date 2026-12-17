"""The corpus cassette shim replays recorded responses and refuses everything else."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

SHIM_DIR = Path(__file__).resolve().parent / "http_cassette"
PROBE = """
import json, sys, urllib.error, urllib.request
results = {}
for url in sys.argv[1:]:
    try:
        with urllib.request.urlopen(urllib.request.Request(url), timeout=1) as response:
            results[url] = ["ok", response.status, response.read().decode()]
    except urllib.error.HTTPError as exc:
        results[url] = ["http_error", exc.code, exc.read().decode()]
    except urllib.error.URLError as exc:
        results[url] = ["unreachable", 0, str(exc.reason)]
print(json.dumps(results))
"""


def probe(cassette: Path, *urls: str) -> dict:
    env = {
        **os.environ,
        "PYTHONPATH": str(SHIM_DIR),
        "DEEPPAPERNOTE_HTTP_CASSETTE": str(cassette),
        "DEEPPAPERNOTE_HTTP_RECORD": "0",
    }
    result = subprocess.run(
        [sys.executable, "-c", PROBE, *urls], env=env, capture_output=True, text=True, check=True
    )
    return json.loads(result.stdout)


def test_replay_serves_recorded_responses_and_lists_misses(tmp_path: Path) -> None:
    cassette = tmp_path / "paper.json"
    cassette.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "responses": {
                    "https://provider.test/ok": {"status": 200, "body": "{\"title\": \"T\"}"},
                    "https://provider.test/limited": {"status": 429, "body": "slow down"},
                },
            }
        ),
        encoding="utf-8",
    )

    results = probe(
        cassette,
        "https://provider.test/ok",
        "https://provider.test/limited",
        "https://provider.test/unrecorded",
    )

    assert results["https://provider.test/ok"] == ["ok", 200, "{\"title\": \"T\"}"]
    assert results["https://provider.test/limited"] == ["http_error", 429, "slow down"]
    assert results["https://provider.test/unrecorded"][0] == "unreachable"
    misses = cassette.with_suffix(".misses").read_text(encoding="utf-8").split()
    assert misses == ["https://provider.test/unrecorded"]


def test_concurrent_metadata_observations_cassette_replay_is_deterministic(tmp_path: Path) -> None:
    import urllib.parse

    scripts_dir = Path(__file__).resolve().parents[1] / "skills" / "deeppapernote" / "scripts"
    doi = "10.1234/cassette"
    arxiv_id = "2501.00001"
    title = "Deterministic Cassette Paper"

    arxiv_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<feed xmlns="http://www.w3.org/2005/Atom" xmlns:arxiv="http://arxiv.org/schemas/atom">'
        "<entry>"
        f"<id>http://arxiv.org/abs/{arxiv_id}v1</id>"
        f"<title>{title}</title>"
        "<summary>Summary text.</summary>"
        "<author><name>Alice Example</name></author>"
        "<published>2025-01-01T00:00:00Z</published>"
        f'<link title="pdf" href="https://arxiv.org/pdf/{arxiv_id}.pdf"/>'
        "</entry>"
        "</feed>"
    )
    crossref_item = {
        "title": [title],
        "DOI": doi,
        "author": [{"given": "Alice", "family": "Example"}],
    }
    openalex_item = {
        "display_name": title,
        "ids": {"doi": f"https://doi.org/{doi}"},
        "publication_year": 2025,
    }
    s2_item = {
        "title": title,
        "year": 2025,
        "externalIds": {"DOI": doi, "ArXiv": arxiv_id},
        "authors": [{"name": "Alice Example"}],
    }

    s2_fields = "title,abstract,year,venue,url,externalIds,authors.name,authors.affiliations"
    arxiv_title_query = f'ti:"{title}"'
    responses = {
        f"https://api.crossref.org/works/{urllib.parse.quote(doi)}": {
            "status": 200,
            "body": json.dumps({"message": crossref_item}),
        },
        f"https://api.crossref.org/works?{urllib.parse.urlencode({'query.title': title, 'rows': 5})}": {
            "status": 200,
            "body": json.dumps({"message": {"items": [crossref_item]}}),
        },
        f"https://api.openalex.org/works/https://doi.org/{urllib.parse.quote(doi, safe='')}": {
            "status": 200,
            "body": json.dumps(openalex_item),
        },
        f"https://api.openalex.org/works?{urllib.parse.urlencode({'search': title, 'per-page': 5})}": {
            "status": 200,
            "body": json.dumps({"results": [openalex_item]}),
        },
        f"https://api.semanticscholar.org/graph/v1/paper/search?{urllib.parse.urlencode({'query': doi, 'limit': 3, 'fields': s2_fields})}": {
            "status": 200,
            "body": json.dumps({"data": [s2_item]}),
        },
        f"https://api.semanticscholar.org/graph/v1/paper/search?{urllib.parse.urlencode({'query': title, 'limit': 5, 'fields': s2_fields})}": {
            "status": 200,
            "body": json.dumps({"data": [s2_item]}),
        },
        f"https://export.arxiv.org/api/query?{urllib.parse.urlencode({'search_query': '', 'id_list': arxiv_id, 'start': 0, 'max_results': 1})}": {
            "status": 200,
            "body": arxiv_xml,
        },
        f"https://export.arxiv.org/api/query?{urllib.parse.urlencode({'search_query': arxiv_title_query, 'id_list': '', 'start': 0, 'max_results': 5})}": {
            "status": 200,
            "body": arxiv_xml,
        },
    }
    cassette = tmp_path / "metadata_concurrent.json"
    cassette.write_text(
        json.dumps({"schema_version": 1, "responses": responses}),
        encoding="utf-8",
    )

    script = (
        "import json, _metadata_sources; "
        f"obs = _metadata_sources.collect_metadata_observations({{'doi': {doi!r}, 'arxiv_id': {arxiv_id!r}, 'title': {title!r}}}); "
        "print(json.dumps([[o['provider'], o['retrieved_by']['kind']] for o in obs]))"
    )
    env = {
        **os.environ,
        "PYTHONPATH": os.pathsep.join([str(SHIM_DIR), str(scripts_dir)]),
        "DEEPPAPERNOTE_HTTP_CASSETTE": str(cassette),
        "DEEPPAPERNOTE_HTTP_RECORD": "0",
        "DEEPPAPERNOTE_DISABLE_SHELL_CONFIG": "1",
    }
    result = subprocess.run(
        [sys.executable, "-c", script],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert json.loads(result.stdout) == [
        ["crossref", "doi"],
        ["openalex", "doi"],
        ["semantic_scholar", "doi"],
        ["arxiv", "arxiv_id"],
        ["semantic_scholar", "title"],
        ["openalex", "title"],
        ["crossref", "title"],
        ["arxiv", "title"],
    ]
    assert not cassette.with_suffix(".misses").exists()
