import ast


_DOC_OWNERS = (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)


def read_source(raw):
    for encoding in ("utf-8-sig", "utf-8", "cp1251"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise ValueError("не вдалося прочитати файл: непідтримуване кодування")


def parse_file(sf):
    try:
        tree = ast.parse(sf.source, filename=sf.name, mode="exec")
    except SyntaxError as exc:
        line = exc.lineno or 1
        return None, f"синтаксична помилка: рядок {line}"
    except (ValueError, TypeError, MemoryError, RecursionError) as exc:
        return None, f"помилка розбору: {exc}"
    return strip_noise(tree), None


def _drop_docstring(node):
    body = getattr(node, "body", None)
    if not isinstance(body, list) or not body:
        return
    first = body[0]
    value = getattr(first, "value", None)
    if (
        isinstance(first, ast.Expr)
        and isinstance(value, ast.Constant)
        and isinstance(value.value, str)
    ):
        del body[0]


def _drop_pass(node):
    body = getattr(node, "body", None)
    if isinstance(body, list) and len(body) > 1:
        body[:] = [stmt for stmt in body if not isinstance(stmt, ast.Pass)]


class _NoiseStripper(ast.NodeTransformer):

    def generic_visit(self, node):
        super().generic_visit(node)
        if isinstance(node, _DOC_OWNERS):
            _drop_docstring(node)
        _drop_pass(node)
        return node


def strip_noise(tree):
    return _NoiseStripper().visit(tree)
