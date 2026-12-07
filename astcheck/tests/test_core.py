import ast
import json
from collections import Counter
from dataclasses import asdict
from astcheck.core.analyze import analyze
from astcheck.core.fingerprint import FileFingerprints, build, node_tag
from astcheck.core.fragments import match_fragments, maximal_shared
from astcheck.core.models import Params, SourceFile
from astcheck.core.parsing import strip_noise
from astcheck.core.similarity import compare


def _report(source_a, source_b, params = None, refs = None):
    sources = [SourceFile("a.py", source_a), SourceFile("b.py", source_b)]
    references = [
        SourceFile(f"ref_{index}.py", text)
        for index, text in enumerate(refs or [])
    ]
    return analyze(sources, references, params or Params())


def _pair(report):
    assert len(report.pairs) == 1
    return report.pairs[0]


SIMPLE = """
def sum_digits(value):
    total = 0
    while value > 0:
        total += value % 10
        value //= 10
    return total


def helper(items):
    result = []
    for item in items:
        result.append(item * 2)
    return result
"""


def test_01_renaming_keeps_ast_identical():
    renamed = """
def add_all_digits(number):
    accumulator = 0
    while number > 0:
        accumulator += number % 10
        number //= 10
    return accumulator


def assist(values):
    output = []
    for element in values:
        output.append(element * 2)
    return output
"""
    params = Params(k=3, use_weights=False)
    pair = _pair(_report(SIMPLE, renamed, params))
    assert pair.ast == 1.0


def test_02_formatting_and_docstrings_do_not_matter():
    styled = '''
"""Модуль із рішенням."""


# Коментар зникає разом із форматуванням.
def sum_digits(value):
    """Підсумовує цифри."""
    total = 0
    while value > 0:
        total += value % 10
        value //= 10
    pass
    return total


def helper(items):
    result = []
    for item in items:
        result.append(item * 2)
    return result
'''
    params = Params(k=3, use_weights=False)
    pair = _pair(_report(SIMPLE, styled, params))
    assert pair.ast == 1.0


def test_03_reordering_independent_functions():
    reordered = """
def helper(items):
    result = []
    for item in items:
        result.append(item * 2)
    return result


def sum_digits(value):
    total = 0
    while value > 0:
        total += value % 10
        value //= 10
    return total
"""
    params = Params(k=3, use_weights=False)
    pair = _pair(_report(SIMPLE, reordered, params))
    assert pair.ast >= 0.8


def test_04_dead_code_lowers_but_does_not_destroy_similarity():
    dead = SIMPLE.replace(
        "    total = 0\n",
        "    total = 0\n    unused = 0\n",
        1,
    )
    params = Params(k=3, use_weights=False)
    pair = _pair(_report(SIMPLE, dead, params))
    assert pair.ast < 1.0
    assert pair.ast >= 0.6


def test_05_different_solutions_score_lower_than_copy():
    different = """
def digit_sum(number):
    text = str(abs(number))
    return sum(int(symbol) for symbol in text)
"""
    renamed = SIMPLE.replace("sum_digits", "add_digits").replace(
        "value", "number"
    )
    params = Params(k=3, use_weights=False)
    copy_pair = _pair(_report(SIMPLE, renamed, params))
    different_pair = _pair(_report(SIMPLE, different, params))
    assert copy_pair.ast == 1.0
    assert different_pair.ast < copy_pair.ast


def test_06_print_and_len_are_not_identical():
    first = """
def show(values):
    total = 0
    for value in values:
        total += value
    print(total)
    return total
"""
    second = first.replace("print(total)", "len(values)")
    params = Params(k=3, use_weights=False)
    pair = _pair(_report(first, second, params))
    assert pair.ast < 1.0
    assert node_tag(ast.parse("print(x)", mode="eval").body.func) != node_tag(
        ast.parse("len(x)", mode="eval").body.func
    )


def test_07_append_and_sort_are_not_identical():
    first = """
def work(values):
    result = []
    for value in values:
        result.append(value)
    return result
"""
    second = first.replace("result.append(value)", "result.sort()")
    params = Params(k=3, use_weights=False)
    pair = _pair(_report(first, second, params))
    assert pair.ast < 1.0
    assert node_tag(ast.parse("a.append(1)").body[0].value.func) != node_tag(
        ast.parse("a.sort()").body[0].value.func
    )


def test_08_reference_skeleton_reduces_similarity():
    skeleton = """
def process(data):
    result = []
    for item in data:
        result.append(item)
    return result
"""
    first = skeleton + """
def first_extra(values):
    total = 0
    for value in values:
        total += value
    return total
"""
    second = skeleton + """
def second_extra(values):
    return [value for value in values if value > 0]
"""
    params = Params(k=3, use_weights=False)
    without_ref = _pair(_report(first, second, params))
    with_ref = _pair(_report(first, second, params, refs=[skeleton]))
    assert with_ref.ast < without_ref.ast
    assert with_ref.ast < 0.9


def test_09_identical_files_degenerate_without_zero_division():
    sources = [SourceFile(f"work_{index}.py", SIMPLE) for index in range(5)]
    report = analyze(sources, [], Params())
    assert len(report.pairs) == 10
    for pair in report.pairs:
        assert pair.ast == 1.0
        assert pair.degenerate
    assert report.degenerate is True
    assert report.baseline_mean == 1.0


def test_10_n_two_falls_back_to_unweighted_jaccard():
    identical = _report(SIMPLE, SIMPLE, Params())
    pair = _pair(identical)
    assert pair.ast == 1.0
    assert pair.degenerate is True

    changed = SIMPLE.replace("total = 0", "total = 1")
    partial = _pair(_report(SIMPLE, changed, Params()))
    assert 0.0 <= partial.ast <= 1.0


def test_11_syntax_error_is_reported_and_others_compared():
    sources = [
        SourceFile("good_a.py", SIMPLE),
        SourceFile("broken.py", "def broken(:\n    pass\n"),
        SourceFile("good_b.py", SIMPLE.replace("sum_digits", "add_digits")),
    ]
    report = analyze(sources, [], Params())
    broken = next(info for info in report.files if info.name == "broken.py")
    assert broken.ok is False
    assert broken.error is not None
    assert "рядок" in broken.error
    assert len(report.pairs) == 1
    assert report.pairs[0].a == "good_a.py"


def test_12_empty_and_comment_only_files_are_too_short():
    sources = [
        SourceFile("empty.py", ""),
        SourceFile("comments.py", "# лише коментар\n# і ще один\n"),
        SourceFile("normal.py", SIMPLE),
    ]
    report = analyze(sources, [], Params())
    empty = next(info for info in report.files if info.name == "empty.py")
    comments = next(info for info in report.files if info.name == "comments.py")
    assert empty.too_short is True
    assert comments.too_short is True
    assert empty.fingerprint_count == 0
    assert len(report.pairs) == 3
    has_insufficient = False
    for pair in report.pairs:
        if pair.insufficient:
            has_insufficient = True
    assert has_insufficient


def test_13_fragments_are_maximal():
    source = """
def calculate(value):
    total = 0
    while value > 0:
        total += value % 10
        value //= 10
    return total
"""
    tree_a = strip_noise(ast.parse(source))
    tree_b = strip_noise(ast.parse(source))
    fp_a = build(tree_a, k=3)
    fp_b = build(tree_b, k=3)
    weights = {digest: 1.0 for digest in fp_a.hashes}
    fragments = match_fragments(fp_a, fp_b, weights)
    shared = set(fp_a.hashes) & set(fp_b.hashes)
    assert fragments
    assert len(fragments) < len(shared)
    for fragment in fragments:
        parents = (
            fp_a.parent_hashes.get(fragment.hash, set())
            | fp_b.parent_hashes.get(fragment.hash, set())
        )
        assert not (parents & shared)


def test_14_analysis_is_deterministic():
    sources = [SourceFile(f"work_{index}.py", SIMPLE) for index in range(4)]
    partial = SourceFile("partial.py", SIMPLE.replace("total = 0", "total = 2"))
    first = analyze(sources + [partial], [], Params())
    second = analyze(sources + [partial], [], Params())
    assert json.dumps(asdict(first), sort_keys=True) == json.dumps(
        asdict(second), sort_keys=True
    )
    assert first.created_at == ""
    assert first.run_id == second.run_id


def test_15_reference_hashes_are_excluded_even_in_fallback():
    ast, _coverage_a, _coverage_b, degenerate = compare(
        {"ref": 5, "common": 1},
        {"ref": 1, "common": 1},
        {"ref": 0.0, "common": 0.0},
        frozenset({"ref"}),
    )
    assert degenerate is True
    assert ast == 1.0


def test_16_docstring_is_removed_only_at_body_start():
    tree = strip_noise(
        ast.parse(
            'def f():\n'
            '    """Документація."""\n'
            "    value = 1\n"
            '    "Звичайний рядковий вираз."\n'
            "    return value\n"
        )
    )
    body = tree.body[0].body
    assert isinstance(body[0], ast.Assign)
    assert isinstance(body[1], ast.Expr)
    assert body[1].value.value == "Звичайний рядковий вираз."
    assert isinstance(body[2], ast.Return)


def test_17_maximality_considers_parents_in_both_files():
    fp_a = FileFingerprints(
        hashes=Counter({"root": 1, "leaf": 1}),
        spans={"root": [(1, 2)], "leaf": [(2, 2)]},
        node_count=2,
        parent_hashes={"leaf": set()},
        hash_sizes={"root": 2, "leaf": 1},
    )
    fp_b = FileFingerprints(
        hashes=Counter({"root": 1, "leaf": 1}),
        spans={"root": [(1, 2)], "leaf": [(2, 2)]},
        node_count=2,
        parent_hashes={"leaf": {"root"}},
        hash_sizes={"root": 2, "leaf": 1},
    )
    assert maximal_shared(fp_a, fp_b) == ["root"]


def test_18_zero_weight_fragments_are_universal():
    fp = build(strip_noise(ast.parse(SIMPLE)), k=3)
    weights = {digest: 0.0 for digest in fp.hashes}
    fragments = match_fragments(fp, fp, weights)
    assert fragments
    for fragment in fragments:
        assert fragment.universal


def test_19_all_reference_hashes_warn_about_no_data():
    report = _report(SIMPLE, SIMPLE, refs=[SIMPLE])
    found = False
    for warning in report.warnings:
        if "не лишилося даних" in warning:
            found = True
    assert found
    for warning in report.warnings:
        assert "незважений Жаккар" not in warning
