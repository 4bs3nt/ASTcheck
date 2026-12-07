import hashlib
import json
import statistics
import sys
from dataclasses import asdict, dataclass
from .clusters import build_clusters
from .fingerprint import FileFingerprints, build
from .fragments import count_shared_fragments
from .models import FileInfo, PairResult, Report
from .parsing import parse_file
from .similarity import compare
from .textutil import text_similarity
from .weights import compute_weights


@dataclass
class AnalysisArtifacts:

    sources: dict[str, str]
    fingerprints: dict[str, FileFingerprints]
    weights: dict[str, float]


def _validate(sources, params):
    if len(sources) < 2:
        raise ValueError("потрібно ≥2 файли для порівняння")
    names = [sf.name for sf in sources]
    if len(names) != len(set(names)):
        raise ValueError("імена файлів мають бути унікальними")
    if params.k < 1:
        raise ValueError("k має бути не менше 1")
    if not 0.0 <= params.threshold <= 1.0:
        raise ValueError("поріг має бути в діапазоні від 0 до 1")
    if params.text_top_n < 0:
        raise ValueError("text_top_n не може бути від’ємним")
    if params.baseline_delta < 0:
        raise ValueError("baseline_delta не може бути від’ємним")
    if params.min_nodes_warn < 1:
        raise ValueError("min_nodes_warn має бути не менше 1")


def _parse_all(sources, params):
    infos = []
    fingerprints = {}
    failed = []
    for sf in sources:
        tree, error = parse_file(sf)
        line_count = len(sf.source.splitlines())
        if tree is None:
            infos.append(FileInfo(sf.name, False, error, 0, 0, line_count, False))
            failed.append(sf.name)
            continue
        fp = build(tree, params.k)
        too_short = fp.node_count < params.min_nodes_warn or not fp.hashes
        infos.append(
            FileInfo(
                name=sf.name,
                ok=True,
                error=None,
                node_count=fp.node_count,
                fingerprint_count=sum(fp.hashes.values()),
                line_count=line_count,
                too_short=too_short,
            )
        )
        fingerprints[sf.name] = fp
    return infos, fingerprints, failed


def _reference_hashes(references, params):
    hashes = set()
    failed = []
    for sf in references:
        tree, _error = parse_file(sf)
        if tree is None:
            failed.append(sf.name)
            continue
        hashes.update(build(tree, params.k).hashes)
    return hashes, failed


def _make_pairs(fingerprints,weights,excluded):
    names = sorted(fingerprints)
    pairs = []
    for index, name_a in enumerate(names):
        fp_a = fingerprints[name_a]
        for name_b in names[index + 1 :]:
            fp_b = fingerprints[name_b]
            insufficient = not fp_a.hashes or not fp_b.hashes
            if insufficient:
                ast = coverage_a = coverage_b = 0.0
                degenerate = False
                shared = 0
            else:
                ast, coverage_a, coverage_b, degenerate = compare(
                    fp_a.hashes, fp_b.hashes, weights, excluded
                )
                shared = count_shared_fragments(fp_a, fp_b)
            pairs.append(
                PairResult(
                    a=name_a,
                    b=name_b,
                    ast=ast,
                    coverage_a=coverage_a,
                    coverage_b=coverage_b,
                    text=None,
                    shared_fragments=shared,
                    verdict="low",
                    degenerate=degenerate,
                    insufficient=insufficient,
                )
            )
    return pairs


def _apply_text(pairs,sources,params):
    order = sorted(range(len(pairs)), key=lambda i: (-pairs[i].ast, pairs[i].a))
    selected = set(order[: params.text_top_n])
    for i, pair in enumerate(pairs):
        if pair.ast >= params.threshold:
            selected.add(i)
    for index in sorted(selected):
        pair = pairs[index]
        pair.text = text_similarity(sources[pair.a], sources[pair.b])


def _verdict(ast, baseline_mean, n_files, params):
    high = ast >= params.threshold and (
        n_files < 5 or ast >= baseline_mean + params.baseline_delta
    )
    if high:
        return "high"
    if 0.5 <= ast < params.threshold:
        return "medium"
    return "low"


def _baseline(pairs):
    if not pairs:
        return 0.0, 0.0
    values = [pair.ast for pair in pairs]
    return sum(values) / len(values), float(statistics.median(values))


def _run_id(sources, references, params):
    digest = hashlib.sha1()
    digest.update(json.dumps(asdict(params), sort_keys=True).encode("utf-8"))
    for sf in sorted(sources, key=lambda item: item.name):
        digest.update(f"\x00s:{sf.name}\x00{sf.source}".encode("utf-8"))
    for sf in sorted(references, key=lambda item: item.name):
        digest.update(f"\x00r:{sf.name}\x00{sf.source}".encode("utf-8"))
    return digest.hexdigest()[:12]


def _build_warnings(
    infos,
    failed,
    ref_failed,
    references,
    pairs,
    baseline_mean,
    degenerate,
    identical,
    n_files,
    only_reference_hashes
):
    messages = []
    if failed:
        messages.append("Файли з помилками розбору виключено: " + ", ".join(failed))
    if ref_failed:
        messages.append("Еталони з помилками розбору пропущено: " + ", ".join(ref_failed))
    empty = [info.name for info in infos if info.ok and info.fingerprint_count == 0]
    if empty:
        messages.append("Недостатньо даних (немає відбитків): " + ", ".join(empty))
    if n_files < 5:
        messages.append(
            f"N={n_files} < 5: зважування й базова лінія ненадійні на малій вибірці."
        )
    has_degenerate = False
    for pair in pairs:
        if pair.degenerate:
            has_degenerate = True
            break
    if has_degenerate:
        if only_reference_hashes:
            messages.append(
                "Після виключення еталонних фрагментів у роботах "
                "не лишилося даних для оцінки."
            )
        else:
            messages.append(
                "Для частини пар ваги обнулилися — застосовано незважений Жаккар."
            )
    if references:
        messages.append(
            f"Еталонів: {len(references)}. Спільні з еталонами фрагменти не впливають на оцінку."
        )
    if degenerate and baseline_mean >= 0.9 and n_files >= 5:
        messages.append(
            "Задача занадто проста: середня схожість "
            f"{round(baseline_mean * 100)}%. Оцінка схожості неінформативна — "
            "додайте еталонні рішення або ускладніть задачу"
        )
    elif degenerate and identical:
        messages.append(
            "Усі роботи структурно ідентичні — оцінка схожості неінформативна."
        )
    if not pairs:
        messages.append("Не вдалося порівняти жодної пари.")
    return messages


def _is_degenerate(identical, n_files, baseline_mean):
    return (n_files >= 5 and baseline_mean >= 0.9) or identical


def _score_pairs(
    fingerprints,
    sources_map,
    weights,
    excluded,
    params
):
    pairs = _make_pairs(fingerprints, weights, excluded)
    _apply_text(pairs, sources_map, params)
    baseline_mean, baseline_median = _baseline(pairs)
    n_files = 0
    for fp in fingerprints.values():
        if fp.hashes:
            n_files += 1
    for pair in pairs:
        pair.verdict = _verdict(pair.ast, baseline_mean, n_files, params)
    pairs.sort(key=lambda pair: (-pair.ast, pair.a, pair.b))
    return pairs, baseline_mean, baseline_median, n_files


def analyze_with_artifacts(sources,references,params):
    sys.setrecursionlimit(10000)
    _validate(sources, params)
    infos, fingerprints, failed = _parse_all(sources, params)
    ref_hashes, ref_failed = _reference_hashes(references, params)
    weights = compute_weights(
        list(fingerprints.values()), ref_hashes, params.use_weights
    )
    sources_map = {sf.name: sf.source for sf in sources}
    pairs, baseline_mean, baseline_median, n_files = _score_pairs(
        fingerprints, sources_map, weights, frozenset(ref_hashes), params
    )
    clusters = build_clusters(pairs, params.threshold)
    identical = bool(pairs)
    for pair in pairs:
        if pair.ast < 0.999999:
            identical = False
            break
    degenerate = _is_degenerate(identical, n_files, baseline_mean)
    work_hashes = set()
    for fp in fingerprints.values():
        work_hashes.update(fp.hashes)
    only_reference_hashes = bool(work_hashes) and work_hashes <= ref_hashes
    warnings = _build_warnings(
        infos,
        failed,
        ref_failed,
        references,
        pairs,
        baseline_mean,
        degenerate,
        identical,
        n_files,
        only_reference_hashes,
    )
    report = Report(
        run_id=_run_id(sources, references, params),
        created_at="",
        params=params,
        files=infos,
        references=[sf.name for sf in references],
        pairs=pairs,
        clusters=clusters,
        baseline_mean=baseline_mean,
        baseline_median=baseline_median,
        degenerate=degenerate,
        warnings=warnings,
    )
    artifacts = AnalysisArtifacts(
        sources=sources_map,
        fingerprints=fingerprints,
        weights=weights,
    )
    return report, artifacts


def analyze(sources,references,params):
    report, _artifacts = analyze_with_artifacts(sources, references, params)
    return report
