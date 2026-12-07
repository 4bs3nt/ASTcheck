import io
import json
import os
import zipfile
from dataclasses import asdict
from pathlib import Path
from urllib.parse import quote

from fastapi.testclient import TestClient

from astcheck.core.analyze import analyze
from astcheck.core.models import Params
from astcheck.ingest import MAX_FILE_BYTES, ingest_uploads
from astcheck.web.app import app
from astcheck.web.i18n import STRINGS, all_strings

client = TestClient(app)

FORBIDDEN = "\u044b\u044d\u044a\u0451\u042b\u042d\u042a\u0401"

ROOT = Path(__file__).resolve().parents[2]
TEXT_SUFFIXES = {".py", ".md", ".js", ".css", ".html", ".bat", ".json"}
SKIP_DIRS = {".git", ".venv", "__pycache__", ".pytest_cache", ".ruff_cache"}


def _has_forbidden(text):
    for char in FORBIDDEN:
        if char in text:
            return True
    return False

SOURCE_A = """
def calculate(value):
    return value + 1
"""

SOURCE_B = """
def compute(number):
    return number + 1
"""


def test_uploaded_run_and_pages():
    index = client.get("/")
    assert index.status_code == 200
    assert not _has_forbidden(index.text)
    assert "demo-btn" not in index.text
    assert "demo-trivial-btn" not in index.text

    response = client.post(
        "/api/analyze",
        files=[
            ("files", ("a.py", SOURCE_A.encode("utf-8"), "text/x-python")),
            ("files", ("b.py", SOURCE_B.encode("utf-8"), "text/x-python")),
        ],
        data={"params": "{}"},
    )
    assert response.status_code == 200
    summary = response.json()
    assert summary["files"] == 2
    run_id = summary["run_id"]

    report = client.get(f"/api/runs/{run_id}").json()
    pair = next(item for item in report["pairs"] if item["ast"] == 1.0)
    detail = client.get(
        f"/api/runs/{run_id}/pair", params={"a": pair["a"], "b": pair["b"]}
    )
    assert detail.status_code == 200
    payload = detail.json()
    assert len(payload["fragments"]) == pair["shared_fragments"]
    assert payload["lines_a"] and payload["lines_b"]

    results = client.get(f"/run/{run_id}")
    assert results.status_code == 200
    assert "Результати аналізу" in results.text
    assert not _has_forbidden(results.text)

    path = f"/run/{run_id}/pair/{quote(pair['a'], safe='')}/{quote(pair['b'], safe='')}"
    page = client.get(path)
    assert page.status_code == 200
    assert "Спільні фрагменти" in page.text
    assert not _has_forbidden(page.text)

    exported = client.get(f"/run/{run_id}/export.json")
    assert exported.status_code == 200
    assert json.loads(exported.text)["run_id"] == run_id
    assert not _has_forbidden(exported.text)

    standalone = client.get(f"/run/{run_id}/export.html")
    assert standalone.status_code == 200
    assert "text/html" in standalone.headers["content-type"]
    assert "attachment" in standalone.headers["content-disposition"]
    assert "window.__ASTCHECK__" in standalone.text
    assert 'id="diff-root"' in standalone.text
    assert "/static/" not in standalone.text
    assert "<script src=" not in standalone.text
    assert "<link rel=\"stylesheet\"" not in standalone.text
    assert not _has_forbidden(standalone.text)


def test_demo_endpoint_is_removed():
    assert client.post("/api/demo").status_code == 404


def test_upload_two_files_and_pair_api():
    files = [
        ("files", ("a.py", SOURCE_A.encode("utf-8"), "text/x-python")),
        ("files", ("b.py", SOURCE_B.encode("utf-8"), "text/x-python")),
    ]
    response = client.post(
        "/api/analyze",
        files=files,
        data={"params": json.dumps({"k": 3, "use_weights": False})},
    )
    assert response.status_code == 200
    run_id = response.json()["run_id"]
    report = client.get(f"/api/runs/{run_id}").json()
    assert len(report["pairs"]) == 1
    assert report["pairs"][0]["ast"] == 1.0


def test_upload_zip_with_refs_folder():
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("work/a.py", SOURCE_A)
        archive.writestr("work/b.py", SOURCE_B)
        archive.writestr("refs/etalon.py", SOURCE_A)
        archive.writestr("__MACOSX/._a.py", "junk")
        archive.writestr("work/notes.txt", "not python")
    response = client.post(
        "/api/analyze",
        files=[("files", ("works.zip", buffer.getvalue(), "application/zip"))],
        data={"params": "{}"},
    )
    assert response.status_code == 200
    run_id = response.json()["run_id"]
    report = client.get(f"/api/runs/{run_id}").json()
    assert len(report["files"]) == 2
    assert report["references"] == ["etalon.py"]


def test_upload_requires_two_files():
    response = client.post(
        "/api/analyze",
        files=[("files", ("a.py", SOURCE_A.encode("utf-8"), "text/x-python"))],
        data={"params": "{}"},
    )
    assert response.status_code == 400
    assert "щонайменше" in response.json()["detail"]


def test_bad_params_and_missing_run():
    bad = client.post(
        "/api/analyze",
        files=[
            ("files", ("a.py", SOURCE_A.encode("utf-8"), "text/x-python")),
            ("files", ("b.py", SOURCE_B.encode("utf-8"), "text/x-python")),
        ],
        data={"params": json.dumps({"k": 0})},
    )
    assert bad.status_code == 400
    missing = client.get("/api/runs/does-not-exist")
    assert missing.status_code == 404


def test_report_and_strings_have_no_russian_letters():
    ingested = ingest_uploads(
        [
            ("a.py", SOURCE_A.encode("utf-8")),
            ("b.py", SOURCE_B.encode("utf-8")),
        ],
        [],
    )
    report = analyze(ingested.files, ingested.refs, Params())
    report_text = json.dumps(asdict(report), ensure_ascii=False)
    assert not _has_forbidden(report_text)
    for value in all_strings().values():
        assert not _has_forbidden(value)
    assert "ru" not in STRINGS
    assert not any(key.startswith("demo_") for key in STRINGS)


def test_ingest_warnings_have_no_russian_letters():
    result = ingest_uploads(
        [
            ("big.py", b"x" * (MAX_FILE_BYTES + 1)),
            ("broken.py", b"\x98\x98"),
            ("notes.txt", b"text"),
        ],
        [],
    )
    assert result.warnings
    for warning in result.warnings:
        assert not _has_forbidden(warning)


def test_project_text_files_have_no_russian_letters():
    offenders = []
    for current, dirs, names in os.walk(ROOT):
        dirs[:] = [name for name in dirs if name not in SKIP_DIRS]
        for name in names:
            path = Path(current) / name
            if path.suffix.lower() not in TEXT_SUFFIXES:
                continue
            text = path.read_text(encoding="utf-8")
            if _has_forbidden(text):
                offenders.append(str(path.relative_to(ROOT)))
    assert offenders == []
