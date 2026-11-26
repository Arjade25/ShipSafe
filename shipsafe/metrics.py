"""In-memory, per-variant health stats over a sliding time window.

The guardrail reads these through the app's /metrics endpoint. Keeping them in
process is enough for a single app instance; with several instances you would
push them to something shared (Prometheus, Redis) instead.
"""

import threading
import time
from collections import deque
from dataclasses import dataclass


@dataclass
class Sample:
    at: float
    latency_ms: float
    error: bool


class VariantMetrics:
    def __init__(self, window_seconds: float = 120.0):
        self.window_seconds = window_seconds
        self._samples: dict[str, deque[Sample]] = {}
        self._exposures: dict[str, int] = {}
        self._conversions: dict[str, int] = {}
        self._lock = threading.Lock()

    def record_request(self, variant: str, latency_ms: float, error: bool, now: float | None = None) -> None:
        now = time.time() if now is None else now
        with self._lock:
            self._samples.setdefault(variant, deque()).append(Sample(now, latency_ms, error))
            self._trim(variant, now)

    def record_exposure(self, variant: str) -> None:
        with self._lock:
            self._exposures[variant] = self._exposures.get(variant, 0) + 1

    def record_conversion(self, variant: str) -> None:
        with self._lock:
            self._conversions[variant] = self._conversions.get(variant, 0) + 1

    def _trim(self, variant: str, now: float) -> None:
        q = self._samples[variant]
        while q and q[0].at < now - self.window_seconds:
            q.popleft()

    def snapshot(self, now: float | None = None) -> dict[str, dict]:
        now = time.time() if now is None else now
        out: dict[str, dict] = {}
        with self._lock:
            variants = set(self._samples) | set(self._exposures) | set(self._conversions)
            for v in sorted(variants):
                if v in self._samples:
                    self._trim(v, now)
                samples = list(self._samples.get(v, ()))
                n = len(samples)
                errors = sum(s.error for s in samples)
                latencies = sorted(s.latency_ms for s in samples)
                p95 = latencies[min(n - 1, int(0.95 * n))] if n else 0.0
                exposures = self._exposures.get(v, 0)
                conversions = self._conversions.get(v, 0)
                out[v] = {
                    "window_requests": n,
                    "window_errors": errors,
                    "error_rate": errors / n if n else 0.0,
                    "p95_ms": round(p95, 1),
                    "exposures": exposures,
                    "conversions": conversions,
                    "conversion_rate": conversions / exposures if exposures else 0.0,
                }
        return out
