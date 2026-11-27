"""ShipSafe demo app: a product search page under a guarded A/B test.

Routes
  GET  /            search page; each visitor is identified by a cookie
  GET  /search      same page, with ?q=
  POST /click       a visitor clicked a result: the experiment's conversion
  GET  /metrics     per-variant health stats for the guardrail
  GET  /dashboard   live view of traffic, health and guardrail state
  POST /admin/fault inject errors or latency into one layout (demo only)
"""

import asyncio
import random
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import Cookie, FastAPI, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse

from . import catalog, pages
from .config import settings
from .flags import FlagService
from .metrics import VariantMetrics

metrics = VariantMetrics()
faults: dict[str, dict] = {}  # layout -> {"error_rate": float, "extra_ms": float}
flags: FlagService | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global flags
    flags = FlagService()
    yield
    flags.close()  # send buffered events before exit


app = FastAPI(title="ShipSafe", lifespan=lifespan)


def _visitor(visitor_id: str | None) -> str:
    return visitor_id or f"v_{uuid.uuid4().hex[:12]}"


async def _apply_fault(layout: str) -> None:
    fault = faults.get(layout)
    if not fault:
        return
    if fault.get("extra_ms"):
        await asyncio.sleep(fault["extra_ms"] / 1000)
    if random.random() < fault.get("error_rate", 0):
        raise RuntimeError(f"injected fault in {layout}")


@app.get("/", response_class=HTMLResponse)
@app.get("/search", response_class=HTMLResponse)
async def search(request: Request, q: str = "", visitor_id: str | None = Cookie(default=None)):
    vid = _visitor(visitor_id)
    a = await asyncio.to_thread(flags.assign, vid)
    # Time only the variant's own work. Flag evaluation latency is the same for
    # every variant and would otherwise make the guardrail blame the variant.
    started = time.perf_counter()
    error = False
    try:
        await _apply_fault(a.layout)
        html = pages.search_page(q, catalog.search(q), a.layout)
        status = 200
    except Exception:
        error = True
        html, status = pages.error_page(), 500
    metrics.record_request(a.layout, (time.perf_counter() - started) * 1000, error)
    if not error:
        metrics.record_exposure(a.layout)
    resp = HTMLResponse(html, status_code=status)
    resp.set_cookie("visitor_id", vid, max_age=60 * 60 * 24 * 30, samesite="lax")
    resp.headers["X-ShipSafe-Layout"] = a.layout
    resp.headers["X-ShipSafe-Halted"] = str(a.halted).lower()
    return resp


@app.post("/click")
async def click(request: Request, visitor_id: str | None = Cookie(default=None)):
    body = await request.json() if request.headers.get("content-type", "").startswith("application/json") else {}
    vid = visitor_id or body.get("visitor_id")
    if not vid:
        return JSONResponse({"error": "no visitor"}, status_code=400)
    layout = body.get("layout", "unknown")
    await asyncio.to_thread(flags.track_conversion, vid, body.get("price"))
    metrics.record_conversion(layout)
    return {"ok": True}


@app.get("/metrics")
async def get_metrics():
    return {"variants": metrics.snapshot(), "faults": faults}


@app.get("/dashboard", response_class=HTMLResponse)
async def dashboard():
    return pages.dashboard_page()


@app.post("/admin/fault")
async def set_fault(layout: str, error_rate: float = 0.0, extra_ms: float = 0.0):
    if error_rate <= 0 and extra_ms <= 0:
        faults.pop(layout, None)
    else:
        faults[layout] = {"error_rate": error_rate, "extra_ms": extra_ms}
    return {"faults": faults}


@app.get("/favicon.ico")
async def favicon():
    return Response(status_code=204)


@app.get("/healthz")
async def healthz():
    return Response("ok")
