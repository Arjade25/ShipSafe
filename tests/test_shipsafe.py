from types import SimpleNamespace

from flagsmith.models import DefaultFlag

from guardrail.guardrail import BreachTracker, Thresholds, find_breaches
from shipsafe.flags import FlagService
from shipsafe.metrics import VariantMetrics

T = Thresholds(max_error_rate=0.05, max_p95_ms=800, min_requests=10)


def test_metrics_window_and_rates():
    m = VariantMetrics(window_seconds=60)
    m.record_request("grid", latency_ms=5, error=False, now=900)  # falls out of the window
    for i in range(10):
        m.record_request("grid", latency_ms=100 + i, error=i < 2, now=1000)
    m.record_exposure("grid"); m.record_exposure("grid"); m.record_conversion("grid")
    s = m.snapshot(now=1000)["grid"]
    assert s["window_requests"] == 10
    assert s["error_rate"] == 0.2
    assert s["conversion_rate"] == 0.5


def stats(n, err, p95):
    return {"window_requests": n, "error_rate": err, "p95_ms": p95}


def test_breaches_ignore_control_and_low_traffic():
    v = {"list": stats(100, 0.5, 2000), "grid": stats(5, 0.5, 2000)}
    assert find_breaches(v, "list", T) == {}


def test_breaches_error_and_latency():
    v = {"grid": stats(100, 0.10, 100), "cards": stats(100, 0.0, 1200), "ok": stats(100, 0.01, 200)}
    b = find_breaches(v, "list", T)
    assert set(b) == {"grid", "cards"}
    assert "error rate" in b["grid"] and "p95" in b["cards"]


class FakeFlags:
    def __init__(self, flags): self.flags = flags
    def get_flag(self, name): return self.flags.get(name, DefaultFlag(enabled=False, value=None))


class FakeClient:
    def __init__(self, layout, halted=""):
        self.layout, self.halted, self.exposures = layout, halted, []
        exp = SimpleNamespace(in_experiment=True, id=1)
        self.flag = SimpleNamespace(enabled=True, value=layout, variant=layout, experiment=exp)

    def get_identity_flags(self, identifier):
        halt = SimpleNamespace(enabled=bool(self.halted), value=self.halted, variant=None)
        return FakeFlags({"search_layout": self.flag, "shipsafe_halt": halt})

    def track_exposure_event(self, name, identifier, value, metadata=None):
        self.exposures.append(identifier)

    def track_event(self, *a, **k): pass
    def close(self): pass


def test_assign_records_exposure_when_healthy():
    c = FakeClient("grid")
    a = FlagService(client=c).assign("u1")
    assert (a.layout, a.in_experiment, a.halted) == ("grid", True, False)
    assert c.exposures == ["u1"]


def test_halted_variant_serves_control_without_exposure():
    c = FakeClient("grid", halted="grid")
    a = FlagService(client=c).assign("u1")
    assert (a.layout, a.halted) == ("list", True)
    assert c.exposures == []


def test_control_is_never_halted():
    c = FakeClient("list", halted="list")
    assert FlagService(client=c).assign("u1").layout == "list"
    assert c.exposures == ["u1"]


def test_single_blip_does_not_halt():
    t = BreachTracker(needed=3)
    assert t.update({"grid": "slow"}) == {}
    assert t.update({}) == {}  # recovered, streak resets
    assert t.update({"grid": "slow"}) == {}
    assert t.update({"grid": "slow"}) == {}
    assert "3 checks in a row" in t.update({"grid": "slow"})["grid"]
