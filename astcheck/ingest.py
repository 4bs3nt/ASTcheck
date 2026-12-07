import io
import zipfile
from dataclasses import dataclass
from .core.models import SourceFile
from .core.parsing import read_source

MAX_FILES = 200
MAX_FILE_BYTES = 200_000
MAX_TOTAL_BYTES = 20 * 1024 * 1024
MAX_ZIP_ENTRIES = 500


@dataclass
class IngestResult:
    files: list[SourceFile]
    refs: list[SourceFile]
    warnings: list[str]


def _basename(name):
    return name.replace("\\", "/").split("/")[-1]


def _unique(name, used):
    if name not in used:
        used.add(name)
        return name
    stem, dot, suffix = name.rpartition(".")
    base, extension = (stem, "." + suffix) if dot else (name, "")
    index = 2
    while f"{base} ({index}){extension}" in used:
        index += 1
    result = f"{base} ({index}){extension}"
    used.add(result)
    return result


def _skip_zip_entry(name):
    parts = name.replace("\\", "/").split("/")
    for part in parts:
        if part == "__MACOSX" or part.startswith("."):
            return True
    return not name.lower().endswith(".py")


def _zip_entries(data, name):
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise ValueError(
            f"не вдалося відкрити ZIP «{name}»: пошкоджений архів"
        ) from exc
    entries = []
    warnings = []
    total = 0
    with archive:
        infos = archive.infolist()
        if len(infos) > MAX_ZIP_ENTRIES:
            raise ValueError(f"у ZIP «{name}» більше {MAX_ZIP_ENTRIES} записів")
        for info in infos:
            if info.is_dir() or _skip_zip_entry(info.filename):
                continue
            with archive.open(info) as handle:
                chunk = handle.read(MAX_FILE_BYTES + 1)
            if len(chunk) > MAX_FILE_BYTES:
                warnings.append(
                    f"занадто великий файл у ZIP пропущено: {_basename(info.filename)}"
                )
                continue
            total += len(chunk)
            if total > MAX_TOTAL_BYTES:
                raise ValueError(f"розпакований ZIP «{name}» більший за 20 МБ")
            entries.append((info.filename, chunk))
    return entries, warnings


def _read_items(items, is_reference, used):
    result = []
    warnings = []
    for raw_name, data in items:
        name = _basename(raw_name)
        if not name:
            continue
        if len(data) > MAX_FILE_BYTES:
            warnings.append(f"занадто великий файл пропущено: {name}")
            continue
        if name.lower().endswith(".zip"):
            entries, zip_warnings = _zip_entries(data, name)
            warnings.extend(zip_warnings)
            for entry_name, entry_data in entries:
                entry_base = _basename(entry_name)
                ref = is_reference or "refs" in entry_name.replace("\\", "/").split("/")[:-1]
                source = _decode(entry_data)
                if source is None:
                    warnings.append(
                        f"помилка кодування, файл пропущено: {entry_base}"
                    )
                    continue
                result.append(SourceFile(_unique(entry_base, used), source, ref))
            continue
        if not name.lower().endswith(".py"):
            warnings.append(f"файл не .py пропущено: {name}")
            continue
        source = _decode(data)
        if source is None:
            warnings.append(f"помилка кодування, файл пропущено: {name}")
            continue
        result.append(SourceFile(_unique(name, used), source, is_reference))
    return result, warnings


def _decode(data):
    try:
        return read_source(data)
    except ValueError:
        return None


def ingest_uploads(files,refs):
    total = 0
    for _name, data in files:
        total += len(data)
    for _name, data in refs:
        total += len(data)
    if total > MAX_TOTAL_BYTES:
        raise ValueError("сумарний розмір файлів більший за 20 МБ")
    used = set()
    sources, warnings_a = _read_items(files, False, used)
    references, warnings_b = _read_items(refs, True, used)
    references.extend(item for item in sources if item.is_reference)
    sources = [item for item in sources if not item.is_reference]
    if len(sources) + len(references) > MAX_FILES:
        raise ValueError(
            f"занадто багато файлів: {len(sources) + len(references)} "
            f"(максимум {MAX_FILES})"
        )
    return IngestResult(
        files=sources,
        refs=references,
        warnings=warnings_a + warnings_b
    )


def collect_folder(path):
    if not path.is_dir():
        raise ValueError(f"теку не знайдено: {path}")
    files = []
    refs = []
    warnings = []
    for item in sorted(path.rglob("*.py")):
        parts = item.relative_to(path).parts
        skip = False
        for part in parts:
            if part == "__pycache__" or part.startswith("."):
                skip = True
                break
        if skip:
            continue
        if item.stat().st_size > MAX_FILE_BYTES:
            warnings.append(f"занадто великий файл пропущено: {item.name}")
            continue
        try:
            data = item.read_bytes()
        except OSError as exc:
            warnings.append(f"не вдалося прочитати {item.name}: {exc}")
            continue
        target = refs if "refs" in parts[:-1] else files
        target.append((item.name, data))
    return files, refs, warnings


def read_zip(path):
    if not path.is_file():
        raise ValueError(f"файл не знайдено: {path}")
    if path.stat().st_size > MAX_TOTAL_BYTES:
        raise ValueError("ZIP більший за 20 МБ")
    return [(path.name, path.read_bytes())], [], []
