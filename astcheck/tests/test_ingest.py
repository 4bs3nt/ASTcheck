import io
import zipfile

import pytest

from astcheck import ingest
from astcheck.ingest import MAX_FILE_BYTES, ingest_uploads


def _zip(entries):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
    return buffer.getvalue()


def test_cp1251_source_is_decoded():
    source = 'def greet():\n    """Привіт."""\n    return 1\n'
    result = ingest_uploads([("cp1251.py", source.encode("cp1251"))], [])
    assert [item.name for item in result.files] == ["cp1251.py"]
    assert "Привіт" in result.files[0].source
    assert result.warnings == []


def test_unknown_encoding_is_skipped_with_warning():
    result = ingest_uploads(
        [("broken.py", b"\x98\x98"), ("ok.py", b"x = 1\n")],
        [],
    )
    assert [item.name for item in result.files] == ["ok.py"]
    found = False
    for warning in result.warnings:
        if "кодування" in warning:
            found = True
    assert found


def test_duplicate_names_get_suffixes():
    result = ingest_uploads(
        [("a.py", b"x = 1\n"), ("a.py", b"x = 2\n"), ("a.py", b"x = 3\n")],
        [],
    )
    assert [item.name for item in result.files] == ["a.py", "a (2).py", "a (3).py"]


def test_zip_entry_over_file_limit_is_skipped_with_warning():
    data = _zip(
        {
            "big.py": b"x = 1\n" + b"#" * MAX_FILE_BYTES,
            "ok.py": b"x = 1\n",
        }
    )
    result = ingest_uploads([("works.zip", data)], [])
    assert [item.name for item in result.files] == ["ok.py"]
    found = False
    for warning in result.warnings:
        if "занадто великий файл у ZIP" in warning:
            found = True
    assert found


def test_zip_entry_count_limit(monkeypatch):
    monkeypatch.setattr(ingest, "MAX_ZIP_ENTRIES", 2)
    data = _zip({"a.py": b"x = 1\n", "b.py": b"y = 2\n", "c.py": b"z = 3\n"})
    with pytest.raises(ValueError, match="записів"):
        ingest_uploads([("works.zip", data)], [])


def test_zip_actual_total_limit(monkeypatch):
    monkeypatch.setattr(ingest, "MAX_TOTAL_BYTES", 300_000)
    payload = b"#" * (MAX_FILE_BYTES - 1)
    data = _zip({"a.py": payload, "b.py": payload})
    with pytest.raises(ValueError, match="20 МБ"):
        ingest_uploads([("works.zip", data)], [])
