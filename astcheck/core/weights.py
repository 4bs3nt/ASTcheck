import math
from collections import Counter



def compute_weights(fps, ref_hashes, use_weights):
    docs = [fp for fp in fps if fp.hashes]
    n = len(docs)
    df = Counter()
    for fp in docs:
        df.update(fp.hashes.keys())

    all_hashes = set(ref_hashes)
    for fp in docs:
        all_hashes.update(fp.hashes)

    weights = {}
    for digest in sorted(all_hashes):
        if digest in ref_hashes:
            weights[digest] = 0.0
        elif not use_weights:
            weights[digest] = 1.0
        elif n > 0 and df.get(digest, 0) > 0:
            weights[digest] = math.log(n / df[digest])
        else:
            weights[digest] = 0.0
    return weights
