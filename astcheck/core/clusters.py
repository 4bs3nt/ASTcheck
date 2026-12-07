from .models import Cluster


class _UnionFind:
    def __init__(self):
        self.parent = {}

    def add(self, item):
        self.parent.setdefault(item, item)

    def find(self, item):
        root = item
        while self.parent[root] != root:
            root = self.parent[root]
        while self.parent[item] != item:
            self.parent[item], item = root, self.parent[item]
        return root

    def union(self, left, right):
        root_left, root_right = self.find(left), self.find(right)
        if root_left != root_right:
            self.parent[root_right] = root_left


def _internal_scores(members, pairs):
    return [pair.ast for pair in pairs if pair.a in members and pair.b in members]


def build_clusters(pairs, threshold):
    uf = _UnionFind()
    for pair in pairs:
        uf.add(pair.a)
        uf.add(pair.b)
        if pair.ast >= threshold:
            uf.union(pair.a, pair.b)

    groups = {}
    for name in uf.parent:
        groups.setdefault(uf.find(name), set()).add(name)

    clusters = []
    for members in groups.values():
        if len(members) < 2:
            continue
        scores = _internal_scores(members, pairs)
        clusters.append(
            Cluster(
                members=sorted(members),
                max_score=max(scores) if scores else 0.0,
                avg_score=sum(scores) / len(scores) if scores else 0.0,
            )
        )
    clusters.sort(key=lambda c: (-c.max_score, -c.avg_score, c.members))
    return clusters
