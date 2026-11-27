# ShipSafe

**A/B tests that can't take your site down.** ShipSafe runs a real experiment with
Flagsmith Experimentation and puts a guardrail around it: if the new variant starts
erroring or slowing down, ShipSafe halts it through a Flagsmith kill-switch flag and
every visitor falls back to the safe version, with no deploy and no restart.

Built for Toggle Wars, the WeMakeDevs × Flagsmith hackathon (Track 01: Test Something Real).

## The experiment

| | |
|---|---|
| App | "Trailhead Gear", a small outdoor-gear store with one search page |
| Flag | `search_layout` (multivariate) |
| Control | `list`: plain text list of results |
| Variant | `grid`: cards with a product image and bold price |
| Metric | `result_click`: the visitor clicked a search result (fires within seconds of a visit) |
| Hypothesis | Showing results as image cards increases result clicks compared with a plain list. |

## How Flagsmith is used

1. **Assignment.** Each visitor has a cookie id used as the Flagsmith identity. The app
   makes one `get_identity_flags` call per visit, reads both flags from it, and records the
   exposure with `track_exposure_event` (the same thing `get_experiment_flag` does, minus a
   second API request, and skipped when the guardrail has halted the variant).
2. **Conversion.** A click on a result calls `track_event("result_click", identifier=...)`.
3. **Guardrail kill switch.** A second, boolean flag `shipsafe_halt` lists halted variants.
   The guardrail service turns it on through the Admin API when a variant breaches its
   thresholds. Flagsmith locks the experiment flag while an experiment runs, so the halt
   goes through this separate flag. A halted visitor is served control and is *not*
   counted as exposed, so the experiment data stays clean.
4. **Safe defaults.** The SDK runs with a `default_flag_handler` and a 2 second timeout.
   If Flagsmith is unreachable, every visitor gets control and the site keeps working.
5. **Rollout.** When the experiment is conclusive, it is ended in Flagsmith and the
   winning value is rolled out with the same `search_layout` flag.

## Architecture

```
 visitors / simulator ──▶ ShipSafe app (FastAPI) ──▶ Flagsmith (flags + events)
                               │  /metrics                 ▲
                               ▼                           │ Admin API: turn on shipsafe_halt
                         Guardrail service ────────────────┘
```

| Path | What it is |
|---|---|
| `shipsafe/app.py` | FastAPI app: search page, click tracking, `/metrics`, `/dashboard`, fault injection |
| `shipsafe/flags.py` | All Flagsmith SDK use: assignment, halt check, conversion events, fallbacks |
| `shipsafe/metrics.py` | Per-variant error rate, p95 latency and conversions over a rolling window |
| `guardrail/guardrail.py` | Watches `/metrics`, halts bad variants via the Flagsmith Admin API |
| `simulator/simulate.py` | Simulated visitors (assumed click rates are printed when it starts) |

## Setup

Requires Python 3.11+.

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
cp .env.example .env   # then fill it in, see below
```

### In Flagsmith

1. Create a project and use the **Development** environment.
2. Create a multivariate flag `search_layout`, enabled, with value `list` (control) and one
   variation with key `grid` and value `grid`.
3. Create a boolean flag `shipsafe_halt`, disabled, value empty. Note its feature id.
4. Make sure the environment has a **warehouse connected** (needed for Experimentation).
5. Create a metric on the event `result_click` (occurrence, higher is better).
6. Create the experiment on `search_layout`: hypothesis above, 100% rollout, 50/50 split,
   primary metric `result_click`, expected direction increase. Launch it.
7. Put the server-side environment key, an Admin API key and the `shipsafe_halt` feature id in `.env`.

## Run

```bash
uvicorn shipsafe.app:app --port 8000                # the app, open http://localhost:8000
python -m guardrail.guardrail                       # the guardrail (add --dry-run to only log)
python -m simulator.simulate --visitors 2000 --rps 5  # traffic
```

Live health view: http://localhost:8000/dashboard

### Demo the guardrail

```bash
curl -X POST 'localhost:8000/admin/fault?layout=grid&error_rate=0.2'   # break the variant
# guardrail logs "HALTING grid", shipsafe_halt turns on in Flagsmith, visitors get list
curl -X POST 'localhost:8000/admin/fault?layout=grid'                  # clear the fault
```

On Windows PowerShell use `curl.exe` instead of `curl`. To un-halt, turn `shipsafe_halt`
off in Flagsmith and clear its value.

## Results

Two batches of simulated traffic, the night of Nov 26 and the morning of Nov 27, 2026:

| Layout | Exposures | Clicked a result |
|---|---|---|
| list (control) | 3,052 | 28.9% |
| grid | 2,486 | 35.1% |

Flagsmith reports grid at **+21.7% lift** with **>99% chance to be best**
(95% credible interval +12.3% to +31.0%), over 5,538 enrolled visitors. The simulator's
built-in difference is +20%, so the experiment recovered the true effect from events alone.
In the second batch, run with the fixed guardrail, both layouts received an even share of
traffic (1,541 vs 1,542 new exposures) and nothing was halted.

Two things we learned:

- **Early results exaggerate.** At 245 visitors Flagsmith showed +81% (interval +9.7% to
  +153%). Waiting for more data brought it down to the real effect.
- **The guardrail fired on a false alarm, and we fixed it.** At visitor ~1,900 it halted grid
  for `p95 836ms > 800ms`. The page timing included the Flagsmith round trip, which is the
  same for every variant. Now only the variant's own work is timed, and a variant must breach
  on 3 checks in a row before it is halted. Halted visitors are never counted as exposed,
  which is why grid has fewer exposures but the comparison stays valid.

## Tests

```bash
pytest
```

## Honesty notes

Traffic is simulated, which the hackathon allows. The simulator's click probabilities
(30% for list, 36% for grid) are assumptions written in `simulator/simulate.py`; the
experiment's job is to detect that difference from the events alone.

## License

MIT
