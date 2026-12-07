import difflib
import re

_WHITESPACE = re.compile(r"[ \t\f\v]+")


def normalize_text(source):
    lines = []
    for raw in source.splitlines():
        line = _WHITESPACE.sub(" ", raw).strip()
        if line:
            lines.append(line)
    return "\n".join(lines)


def text_similarity(source_a, source_b):
    left = normalize_text(source_a)
    right = normalize_text(source_b)
    matcher = difflib.SequenceMatcher(None, left, right, autojunk=False)
    return matcher.ratio()
