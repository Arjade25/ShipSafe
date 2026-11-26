"""HTML for the demo pages. Kept as plain strings so there is no build step."""

import html
import json

BASE_CSS = """
:root{--bg:#f7f7f5;--fg:#1d1d1b;--muted:#6b6b66;--card:#fff;--line:#e4e4df;--accent:#2f6f4f;--bad:#b3261e}
@media (prefers-color-scheme: dark){:root{--bg:#161615;--fg:#ececea;--muted:#a3a39d;--card:#222220;--line:#33332f;--accent:#6fbf94;--bad:#f2867d}}
*{box-sizing:border-box}body{margin:0;font:16px/1.5 system-ui,sans-serif;background:var(--bg);color:var(--fg)}
main{max-width:960px;margin:0 auto;padding:24px 16px}h1{font-size:22px;margin:0 0 16px}
form{display:flex;gap:8px;margin-bottom:20px}input{flex:1;padding:10px 12px;border:1px solid var(--line);border-radius:8px;background:var(--card);color:var(--fg)}
button{padding:10px 16px;border:0;border-radius:8px;background:var(--accent);color:#fff;cursor:pointer}
.muted{color:var(--muted);font-size:14px}
"""

LIST_CSS = """.results{display:flex;flex-direction:column;gap:6px}
.r{display:flex;justify-content:space-between;padding:10px 12px;border-bottom:1px solid var(--line);cursor:pointer}
.r .e{display:none}"""

GRID_CSS = """.results{display:grid;grid-template-columns:repeat(auto-fill,minmax(170px,1fr));gap:12px}
.r{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px;cursor:pointer;display:flex;flex-direction:column;gap:6px}
.r .e{font-size:48px;line-height:1}.r .p{font-weight:600;color:var(--accent)}"""


def search_page(q: str, results: list[dict], layout: str) -> str:
    css = GRID_CSS if layout == "grid" else LIST_CSS
    items = "".join(
        f'<div class="r" data-id="{p["id"]}" data-price="{p["price"]}">'
        f'<span class="e">{p["emoji"]}</span><span class="n">{html.escape(p["name"])}</span>'
        f'<span class="p">${p["price"]}</span></div>'
        for p in results
    )
    return f"""<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Trailhead Gear</title>
<style>{BASE_CSS}{css}</style></head><body><main>
<h1>Trailhead Gear</h1>
<form action="/search"><input name="q" value="{html.escape(q)}" placeholder="Search gear"><button>Search</button></form>
<div class="results">{items}</div>
<p class="muted">Demo store for ShipSafe. Layout: {html.escape(layout)}</p>
</main><script>
const LAYOUT={json.dumps(layout)};
document.querySelectorAll('.r').forEach(el=>el.addEventListener('click',()=>{{
  fetch('/click',{{method:'POST',headers:{{'content-type':'application/json'}},
    body:JSON.stringify({{layout:LAYOUT,product:+el.dataset.id,price:+el.dataset.price}})}});
  el.style.outline='2px solid var(--accent)';
}}));
</script></body></html>"""


def error_page() -> str:
    return "<!doctype html><title>Error</title><p>Something went wrong. Please try again.</p>"


def dashboard_page() -> str:
    return f"""<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>ShipSafe dashboard</title>
<style>{BASE_CSS}
table{{width:100%;border-collapse:collapse;background:var(--card);border:1px solid var(--line);border-radius:12px;overflow:hidden}}
th,td{{padding:10px 12px;text-align:right;border-bottom:1px solid var(--line)}}th:first-child,td:first-child{{text-align:left}}
.bad{{color:var(--bad);font-weight:600}}.wrap{{overflow-x:auto}}
</style></head><body><main>
<h1>ShipSafe live dashboard</h1>
<p class="muted">Health is a rolling 2-minute window. Conversion counts are local to this app instance; the experiment's official results are in Flagsmith.</p>
<div class="wrap"><table><thead><tr><th>Layout</th><th>Exposures</th><th>Clicks</th><th>Conv. rate</th>
<th>Requests (2m)</th><th>Error rate</th><th>p95 ms</th></tr></thead><tbody id="rows"></tbody></table></div>
<p id="faults" class="muted"></p>
</main><script>
async function tick(){{
  const r=await fetch('/metrics');const d=await r.json();
  document.getElementById('rows').innerHTML=Object.entries(d.variants).map(([v,m])=>`<tr><td>${{v}}</td>
  <td>${{m.exposures}}</td><td>${{m.conversions}}</td><td>${{(m.conversion_rate*100).toFixed(1)}}%</td>
  <td>${{m.window_requests}}</td><td class="${{m.error_rate>0.05?'bad':''}}">${{(m.error_rate*100).toFixed(1)}}%</td>
  <td>${{m.p95_ms}}</td></tr>`).join('');
  const f=Object.entries(d.faults);document.getElementById('faults').textContent=f.length?'Injected faults: '+JSON.stringify(d.faults):'';
}}
tick();setInterval(tick,2000);
</script></body></html>"""
