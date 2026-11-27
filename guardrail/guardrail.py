"""ShipSafe guardrail: halts an unhealthy experiment variant through Flagsmith.

Every few seconds it reads per-variant health from the app's /metrics endpoint.
When a non-control variant's error rate or p95 latency crosses its threshold
(and it has enough traffic to judge), it turns on the GUARDRAIL_FLAG in Flagsmith
and adds that variant to the flag's value. Every app instance picks this up on
its next flag evaluation and serves control instead. No deploy, no restart.

The experiment flag itself is locked while an experiment runs, which is why the
halt goes through a separate kill-switch flag.

Run:  python -m guardrail.guardrail --app http://localhost:8000
      add --dry-run to log decisions without touching Flagsmith.
"""

import argparse
import logging
import os
import time
from dataclasses import dataclass

import httpx
from dotenv import load_dotenv

load_dotenv()
log = logging.getLogger("shipsafe.guardrail")


@dataclass(frozen=True)
class Thresholds:
    max_error_rate: float = float(os.getenv("GUARDRAIL_MAX_ERROR_RATE", "0.05"))
    max_p95_ms: float = float(os.getenv("GUARDRAIL_MAX_P95_MS", "800"))
    min_requests: int = int(os.getenv("GUARDRAIL_MIN_REQUESTS", "50"))
    # A variant must breach on this many checks in a row before it is halted,
    # so a single slow blip does not end a healthy variant.
    consecutive: int = int(os.getenv("GUARDRAIL_CONSECUTIVE", "3"))


def find_breaches(variants: dict[str, dict], control: str, t: Thresholds) -> dict[str, str]:
    """Return {variant: reason} for every non-control variant that breaks a threshold."""
    breaches = {}
    for name, m in variants.items():
        if name == control or m["window_requests"] < t.min_requests:
            continue
        if m["error_rate"] > t.max_error_rate:
            breaches[name] = f"error rate {m['error_rate']:.1%} > {t.max_error_rate:.1%}"
        elif m["p95_ms"] > t.max_p95_ms:
            breaches[name] = f"p95 {m['p95_ms']:.0f}ms > {t.max_p95_ms:.0f}ms"
    return breaches


class BreachTracker:
    """Counts consecutive breaching checks per variant."""

    def __init__(self, needed: int):
        self.needed = needed
        self.streak: dict[str, int] = {}

    def update(self, breaches: dict[str, str]) -> dict[str, str]:
        """Return the breaches that have now lasted long enough to act on."""
        for v in list(self.streak):
            if v not in breaches:
                del self.streak[v]
        ready = {}
        for v, reason in breaches.items():
            self.streak[v] = self.streak.get(v, 0) + 1
            if self.streak[v] >= self.needed:
                ready[v] = f"{reason} on {self.streak[v]} checks in a row"
        return ready


class FlagsmithHalt:
    """Reads and writes the guardrail flag with Flagsmith's Admin API."""

    def __init__(self, api_base: str, admin_key: str, environment_key: str, feature_id: str):
        self.url = f"{api_base.rstrip('/')}/__future__/environments/{environment_key}/features/{feature_id}/"
        self.http = httpx.Client(headers={"Authorization": f"Api-Key {admin_key}"}, timeout=10)

    def current(self) -> set[str]:
        r = self.http.get(self.url)
        r.raise_for_status()
        d = r.json()["environment_default"]
        raw = (d.get("value") or {}).get("value") or ""
        return {v.strip() for v in str(raw).split(",") if v.strip()} if d.get("enabled") else set()

    def set(self, halted: set[str]) -> None:
        body = {"environment_default": {
            "enabled": bool(halted),
            "value": {"type": "string", "value": ",".join(sorted(halted))},
        }}
        r = self.http.patch(self.url, json=body)
        r.raise_for_status()


def run(app_url: str, control: str, interval: float, dry_run: bool) -> None:
    t = Thresholds()
    halt = None
    if not dry_run:
        halt = FlagsmithHalt(
            os.getenv("FLAGSMITH_ADMIN_API_URL", "https://api.flagsmith.com/api/"),
            os.environ["FLAGSMITH_ADMIN_API_KEY"],
            os.environ["FLAGSMITH_ENVIRONMENT_API_KEY"],
            os.environ["GUARDRAIL_FEATURE_ID"],
        )
    halted: set[str] = halt.current() if halt else set()
    tracker = BreachTracker(t.consecutive)
    log.info("watching %s (control=%s, thresholds=%s, halted=%s)", app_url, control, t, halted or "none")
    with httpx.Client(timeout=5) as http:
        while True:
            try:
                variants = http.get(f"{app_url.rstrip('/')}/metrics").json()["variants"]
                breaches = find_breaches(variants, control, t)
                for variant, reason in breaches.items():
                    if variant not in halted:
                        log.info("breach %s: %s (%d/%d)", variant, reason, tracker.streak.get(variant, 0) + 1, t.consecutive)
                for variant, reason in tracker.update(breaches).items():
                    if variant in halted:
                        continue
                    log.warning("HALTING %s: %s", variant, reason)
                    halted.add(variant)
                    if halt:
                        halt.set(halted)
            except Exception as e:  # keep watching through blips
                log.error("check failed: %s", e)
            time.sleep(interval)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--app", default="http://localhost:8000")
    p.add_argument("--control", default=os.getenv("CONTROL_VARIANT", "list"))
    p.add_argument("--interval", type=float, default=5.0)
    p.add_argument("--dry-run", action="store_true")
    a = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    run(a.app, a.control, a.interval, a.dry_run)


if __name__ == "__main__":
    main()
