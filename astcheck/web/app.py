import asyncio
import json
from dataclasses import asdict, replace
from datetime import datetime, timezone
from pathlib import Path
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from ..core.analyze import analyze_with_artifacts
from ..core.models import Params
from ..ingest import (MAX_FILE_BYTES,MAX_TOTAL_BYTES,ingest_uploads)
from .details import json_for_script, pair_payload, summary
from .export import build_standalone_html
from .i18n import all_strings, t
from .store import RunData, store

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
_STATIC_MTIMES = [
    path.stat().st_mtime for path in STATIC_DIR.iterdir() if path.is_file()
]
STATIC_VERSION = str(int(max(_STATIC_MTIMES, default=0.0)))

app = FastAPI(title="ASTCheck", docs_url=None, redoc_url=None)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))
templates.env.globals["static_version"] = STATIC_VERSION


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _parse_params(raw):
    try:
        data = json.loads(raw) if raw.strip() else {}
    except json.JSONDecodeError as exc:
        raise HTTPException(400, t("err_bad_params")) from exc
    if not isinstance(data, dict):
        raise HTTPException(400, t("err_bad_params"))
    defaults = Params()
    try:
        use_weights = data.get("use_weights", defaults.use_weights)
        return Params(
            k=int(data.get("k", defaults.k)),
            threshold=float(data.get("threshold", defaults.threshold)),
            use_weights=use_weights if isinstance(use_weights, bool) else bool(use_weights),
            baseline_delta=float(data.get("baseline_delta", defaults.baseline_delta)),
            min_nodes_warn=int(data.get("min_nodes_warn", defaults.min_nodes_warn)),
            text_top_n=int(data.get("text_top_n", defaults.text_top_n)),
        )
    except (TypeError, ValueError) as exc:
        raise HTTPException(400, t("err_bad_params")) from exc


async def _read_uploads(files):
    items = []
    total = 0
    for upload in files:
        name = upload.filename or "file.py"
        is_zip = name.lower().endswith(".zip")
        limit = MAX_TOTAL_BYTES if is_zip else MAX_FILE_BYTES
        data = await upload.read(limit + 1)
        await upload.close()
        if len(data) > limit:
            message = t("err_zip_size", name=name) if is_zip else t("err_file_size", name=name)
            raise HTTPException(400, message)
        total += len(data)
        if total > MAX_TOTAL_BYTES:
            raise HTTPException(400, t("err_total_size"))
        items.append((name, data))
    return items


async def _finish(sources, refs, warnings, params):
    if len(sources) < 2:
        raise HTTPException(400, t("err_no_files"))
    try:
        report, artifacts = await asyncio.to_thread(
            analyze_with_artifacts, sources, refs, params
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    report = replace(
        report, created_at=_now(), warnings=warnings + report.warnings
    )
    run = RunData(report=report, artifacts=artifacts)
    store.put(run)
    return run


@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    return templates.TemplateResponse(
        request,
        "index.html",
        {
            "t": t,
            "page_title": t("app_title"),
            "messages_json": json_for_script(all_strings()),
            "active_page": "upload",
        },
    )


@app.post("/api/analyze")
async def api_analyze(
    files: list[UploadFile] = File(default=[]),
    refs: list[UploadFile] = File(default=[]),
    params: str = Form(default="{}")
):
    params_obj = _parse_params(params)
    items = await _read_uploads(files)
    ref_items = await _read_uploads(refs)
    try:
        ingested = ingest_uploads(items, ref_items)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    run = await _finish(
        ingested.files, ingested.refs, ingested.warnings, params_obj
    )
    return JSONResponse(summary(run))


@app.get("/api/runs/{run_id}")
async def api_run(run_id: str):
    run = store.get(run_id)
    if run is None:
        raise HTTPException(404, t("err_run_not_found"))
    return JSONResponse(asdict(run.report))


@app.get("/api/runs/{run_id}/pair")
async def api_pair(run_id: str, a: str, b: str):
    run = store.get(run_id)
    if run is None:
        raise HTTPException(404, t("err_run_not_found"))
    payload = pair_payload(run, a, b)
    if payload is None:
        raise HTTPException(404, t("err_pair_not_found"))
    return JSONResponse(payload)


@app.get("/run/{run_id}", response_class=HTMLResponse)
async def results_page(request: Request, run_id: str):
    run = store.get(run_id)
    if run is None:
        raise HTTPException(404, t("err_run_not_found"))
    payload = {"messages": all_strings(), "report": asdict(run.report), "page": "results"}
    return templates.TemplateResponse(
        request,
        "results.html",
        {
            "t": t,
            "page_title": t("results_title"),
            "report": run.report,
            "payload_json": json_for_script(payload),
            "active_page": "results",
        },
    )


@app.get("/run/{run_id}/pair/{name_a}/{name_b}", response_class=HTMLResponse)
async def pair_page(request: Request, run_id: str, name_a: str, name_b: str):
    run = store.get(run_id)
    if run is None:
        raise HTTPException(404, t("err_run_not_found"))
    pair = pair_payload(run, name_a, name_b)
    if pair is None:
        raise HTTPException(404, t("err_pair_not_found"))
    payload = {
        "messages": all_strings(),
        "pair": pair,
        "run_id": run_id,
        "params": asdict(run.report.params),
        "standalone": False,
        "page": "pair",
    }
    return templates.TemplateResponse(
        request,
        "pair.html",
        {
            "t": t,
            "page_title": t("pair_title"),
            "report": run.report,
            "pair": pair,
            "payload_json": json_for_script(payload),
            "active_page": "results",
        },
    )


@app.get("/run/{run_id}/export.json")
async def export_json(run_id: str):
    run = store.get(run_id)
    if run is None:
        raise HTTPException(404, t("err_run_not_found"))
    body = json.dumps(asdict(run.report), ensure_ascii=False, indent=2)
    return Response(
        content=body + "\n",
        media_type="application/json; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="astcheck-{run_id}.json"'
        },
    )


@app.get("/run/{run_id}/export.html")
async def export_html(run_id: str):
    run = store.get(run_id)
    if run is None:
        raise HTTPException(404, t("err_run_not_found"))
    body = await asyncio.to_thread(build_standalone_html, run)
    return Response(
        content=body,
        media_type="text/html; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="astcheck-{run_id}.html"'
        },
    )
