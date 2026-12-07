import ast
import builtins
import hashlib
from collections import Counter
from dataclasses import dataclass

_BUILTINS = frozenset(dir(builtins))


@dataclass
class FileFingerprints:
    hashes: Counter[str]
    spans: dict[str, list[tuple[int, int]]]
    node_count: int
    parent_hashes: dict[str, set[str]]
    hash_sizes: dict[str, int]


def _is_ctx(node):
    return isinstance(node, ast.expr_context)


def node_tag(node):
    if isinstance(node, ast.Name):
        return "Name:" + node.id if node.id in _BUILTINS else "Name"
    if isinstance(node, ast.Constant):
        value = node.value
        return f"Const:{type(value).__name__}:{value!r}"
    if isinstance(node, ast.Attribute):
        return "attr:" + node.attr
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return type(node).__name__
    if isinstance(node, ast.arg):
        return "arg"
    if isinstance(node, ast.keyword):
        return "kw:" + (node.arg or "**")
    if isinstance(node, ast.Import):
        names = ",".join(sorted(alias.name for alias in node.names))
        return "Import:" + names
    if isinstance(node, ast.ImportFrom):
        names = ",".join(sorted(alias.name for alias in node.names))
        return f"ImportFrom:{node.module or ''}:{node.level}:{names}"
    if isinstance(node, (ast.Global, ast.Nonlocal)):
        return f"{type(node).__name__}:{len(node.names)}"
    if isinstance(node, ast.ExceptHandler):
        return "ExceptHandler"
    return type(node).__name__


def _children(node):
    return [child for child in ast.iter_child_nodes(node) if not _is_ctx(child)]


def _hash_tree(tree):
    hashes = {}
    sizes = {}
    parent_hashes = {}
    nodes = []
    stack = [(tree, False)]

    while stack:
        node, ready = stack.pop()
        if not ready:
            nodes.append(node)
            stack.append((node, True))
            for child in reversed(_children(node)):
                stack.append((child, False))
            continue
        kids = _children(node)
        child_hashes = ",".join(hashes[id(child)] for child in kids)
        payload = f"{node_tag(node)}({child_hashes})"
        digest = hashlib.sha1(payload.encode("utf-8")).hexdigest()[:16]
        hashes[id(node)] = digest
        sizes[id(node)] = 1 + sum(sizes[id(child)] for child in kids)
        for child in kids:
            parent_hashes.setdefault(hashes[id(child)], set()).add(digest)

    return hashes, sizes, parent_hashes, nodes


def _emit(nodes, hashes, sizes, k):
    counter = Counter()
    spans = {}
    hash_sizes = {}
    for node in nodes:
        line = getattr(node, "lineno", None)
        end = getattr(node, "end_lineno", None)
        size = sizes[id(node)]
        if not isinstance(line, int) or not isinstance(end, int) or size < k:
            continue
        digest = hashes[id(node)]
        counter[digest] += 1
        spans.setdefault(digest, []).append((line, end))
        hash_sizes[digest] = size
    return counter, spans, hash_sizes


def build(tree, k = 3):
    if isinstance(tree, ast.Module) and tree.body:
        tree.lineno = 1
        tree.end_lineno = tree.body[-1].end_lineno
    hashes, sizes, parent_hashes, nodes = _hash_tree(tree)
    counter, spans, hash_sizes = _emit(nodes, hashes, sizes, k)
    return FileFingerprints(
        hashes=counter,
        spans=spans,
        node_count=len(nodes),
        parent_hashes=parent_hashes,
        hash_sizes=hash_sizes,
    )
