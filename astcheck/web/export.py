from dataclasses import asdict
from functools import lru_cache
from pathlib import Path
from jinja2 import Environment, FileSystemLoader, select_autoescape
from .details import json_for_script, pair_payload
from .i18n import all_strings, t

BASE_DIR = Path(__file__).resolve().parent
TEMPLATES_DIR = BASE_DIR / "templates"
STATIC_DIR = BASE_DIR / "static"

_env = Environment(
    loader=FileSystemLoader(str(TEMPLATES_DIR)),
    autoescape=select_autoescape(("html", "xml")),
    trim_blocks=True,
    lstrip_blocks=True,
)


@lru_cache(maxsize=2)
def _asset(name):
    return (STATIC_DIR / name).read_text(encoding="utf-8")


def pair_details(run):
    details = {}
    for pair in run.report.pairs:
        payload = pair_payload(run, pair.a, pair.b)
        if payload is not None:
            details[f"{pair.a}\u0000{pair.b}"] = payload
    return details


def build_standalone_html(run):
    payload = {
        "messages": all_strings(),
        "report": asdict(run.report),
        "details": pair_details(run),
        "standalone": True,
        "page": "results",
    }
    template = _env.get_template("export.html")
    return template.render(
        t=t,
        report=run.report,
        payload_json=json_for_script(payload),
        css=_asset("style.css"),
        app_js=_asset("app.js"),
    )
