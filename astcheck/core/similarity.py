from collections.abc import Mapping

Weights = Mapping[str, float]


def _sums(
    counter_a,
    counter_b,
    weights,
    default,
    unweighted = False,
    excluded = frozenset()
):
    inter = union = total_a = total_b = 0.0
    for digest in sorted((set(counter_a) | set(counter_b)) - excluded):
        count_a = counter_a.get(digest, 0)
        count_b = counter_b.get(digest, 0)
        weight = 1.0 if unweighted else weights.get(digest, default)
        inter += min(count_a, count_b) * weight
        union += max(count_a, count_b) * weight
        total_a += count_a * weight
        total_b += count_b * weight
    return inter, union, total_a, total_b


def compare(counter_a, counter_b, weights, excluded = frozenset()):
    inter, union, total_a, total_b = _sums(
        counter_a, counter_b, weights, 0.0, excluded=excluded
    )
    degenerate = union == 0.0
    if degenerate:
        inter, union, total_a, total_b = _sums(
            counter_a, counter_b, weights, 1.0, unweighted=True, excluded=excluded
        )
    ast = inter / union if union > 0 else 0.0
    coverage_a = inter / total_a if total_a > 0 else 0.0
    coverage_b = inter / total_b if total_b > 0 else 0.0
    return ast, coverage_a, coverage_b, degenerate
