
from .models import Fragment


def maximal_shared(fp_a, fp_b):
    shared = set(fp_a.hashes) & set(fp_b.hashes)
    maximal = [
        digest
        for digest in shared
        if not (
            (
                fp_a.parent_hashes.get(digest, set())
                | fp_b.parent_hashes.get(digest, set())
            )
            & shared
        )
    ]
    return sorted(maximal)


def match_fragments(fp_a, fp_b, weights):
    fragments = []
    for digest in maximal_shared(fp_a, fp_b):
        spans_a = sorted(fp_a.spans[digest])
        spans_b = sorted(fp_b.spans[digest])
        weight = weights.get(digest, 1.0)
        size = fp_a.hash_sizes.get(digest, 0)
        for (a_start, a_end), (b_start, b_end) in zip(spans_a, spans_b):
            fragments.append(
                Fragment(
                    hash=digest,
                    weight=weight,
                    size=size,
                    a_start=a_start,
                    a_end=a_end,
                    b_start=b_start,
                    b_end=b_end,
                    universal=weight == 0.0,
                )
            )
    fragments.sort(key=lambda f: (-f.weight * f.size, -f.size, f.hash, f.a_start))
    return fragments


def count_shared_fragments(fp_a, fp_b):
    total = 0
    for digest in maximal_shared(fp_a, fp_b):
        total += min(len(fp_a.spans[digest]), len(fp_b.spans[digest]))
    return total
