import asyncio

import pytest

import arrival
import lab


@pytest.mark.parametrize("cap", [4, 8])
def test_tcp_trace(cap):
    report = asyncio.run(arrival.run(cap))
    assert report["peak"] == cap
    assert report["summary"]["accuracy"] == 1
    assert {k: v["requests"] for k, v in report["observed_gateway_tiers"].items()} == {
        "L0": 4, "L1_OV": 8, "L2": 4}
    rows = report["samples"]
    assert max(r["queue_ms"] for r in rows) > 50
    for r, spec in zip(rows, arrival.trace(), strict=True):
        assert spec.items() <= r.items()
        assert r["actual_route"] is None
        assert r["arrival_ms"] <= r["ready_ms"] <= r["dispatch_ms"]
        assert r["dispatch_ms"] < r["first_token_ms"] < r["completion_ms"]
        assert r["ttft_ms"] == pytest.approx(r["queue_ms"] + r["service_ttft_ms"])


def test_deadline_and_missing_route():
    rows = [arrival.finish(dict(arrival_ms=10, deadline_ms=100, expected="Y"), end, answer, error)
            for end, answer, error in [(100, "Y", None), (100.01, "Y", None),
                                       (50, "N", None), (99, None, "incomplete")]]
    stats = arrival.summary(rows)
    assert stats["on_time_correct_rate"] == .25
    assert stats["accuracy"] == .5
    assert stats["completions"] == 3
    assert stats["outcomes"] == dict(on_time=1, late=1, wrong=1, incomplete=1)


def test_fake_clock_backlog(monkeypatch):
    plan = tuple(arrival.trace())[:4]
    monkeypatch.setattr(arrival, "trace", lambda: (r.copy() for r in plan))
    tick = [0]

    async def send(row, start, first):
        first(5)
        tick[0] += .2
        return row["expected"]

    report = asyncio.run(arrival.replay(send, 1, cutoff=350, clock=lambda: tick[0]))
    assert report["summary"]["outcomes"] == dict(on_time=1, timeout=1, queue_timeout=2)
    assert report["samples"][1]["ttft_ms"] == pytest.approx(205)
    assert report["samples"][2]["dispatch_ms"] is None


def test_all_errors():
    async def fail(row, start, first):
        if row["id"] % 2:
            raise asyncio.TimeoutError
        raise ValueError("incomplete SSE")

    report = asyncio.run(arrival.replay(fail, 4))
    stats = report["summary"]
    assert stats["outcomes"] == dict(timeout=8, incomplete=8)
    assert stats["accuracy"] == stats["on_time_correct_rate"] == 0
    assert stats["completion_only_e2e_ms"] == dict(p50=None, p95=None)
    legacy = lab.summarize([dict(error="timeout")], 1)
    assert legacy["accuracy"] == 0 and legacy["e2e_ms"]["p95"] is None
