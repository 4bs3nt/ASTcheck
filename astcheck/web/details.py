import json
from dataclasses import asdict
from ..core.fragments import match_fragments

def json_for_script(payload):
    text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    return (
        text.replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
    )

def find_pair(run, name_a, name_b):
    left, right = sorted((name_a, name_b))
    for pair in run.report.pairs:
        if pair.a == left and pair.b == right:
            return pair
    return None

def pair_payload(run, name_a, name_b):
    pair = find_pair(run, name_a, name_b)
    if pair is None:
        return None
    fp_a = run.artifacts.fingerprints[pair.a]
    fp_b = run.artifacts.fingerprints[pair.b]
    fragments = match_fragments(fp_a, fp_b, run.artifacts.weights)
    payload = asdict(pair)
    payload["fragments"] = [asdict(fragment) for fragment in fragments]
    payload["lines_a"] = run.artifacts.sources[pair.a].splitlines()
    payload["lines_b"] = run.artifacts.sources[pair.b].splitlines()
    return payload

def summary(run):
    report = run.report
    max_ast = max((pair.ast for pair in report.pairs), default=0.0)
    errors = 0
    for info in report.files:
        if not info.ok:
            errors += 1
    return {
        "run_id": report.run_id,
        "files": len(report.files),
        "pairs": len(report.pairs),
        "clusters": len(report.clusters),
        "errors": errors,
        "baseline_mean": report.baseline_mean,
        "baseline_median": report.baseline_median,
        "max_ast": max_ast,
        "degenerate": report.degenerate,
        "warnings": report.warnings,
    }
