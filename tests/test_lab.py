import asyncio
from types import SimpleNamespace

import httpx
import pytest

import lab


def test_routes(monkeypatch):
    seen = []
    original = lab.remote

    def record(request):
        seen.append(request.url.path)
        return original(request)

    monkeypatch.setattr(lab, "remote", record)
    report = asyncio.run(lab.run(SimpleNamespace(
        port=None, models=lab.MODELS, repeat=2, concurrency=2, timeout=5, nvidia=False)))
    assert seen == ["/v1/chat/completions"] * 4
    assert report["mode"] == "mock-asgi"
    assert {k: v["requests"] for k, v in report["mock_routes"].items()} == {
        "L0": 4, "L1_OV": 4, "L2": 4}
    assert len(report["groups"]) == 3
    for group in report["groups"]:
        assert group["summary"]["accuracy"] == 1
        assert group["summary"]["success"] == 4
        assert group["summary"]["ttft_ms"]["p95"] is None
        assert group["device"] is None


@pytest.mark.parametrize("status,text,error", [
    (503, "", "http_503"),
    (200, "data: broken", "JSONDecodeError"),
    (200, "data: [DONE]", "ValueError"),
    (200, 'data: {"choices":[{"delta":{"content":"4"}}]}', "ValueError"),
    (200, 'data: {"choices":[{"delta":{"content":"[Local AI Error: bad]"}}]}\ndata: [DONE]', "ValueError"),
    (200, ': ping\ndata: {"choices":[{"delta":{"role":"assistant"}}]}\n'
          'data: {"choices":[{"delta":{"content":"4"}}]}\ndata: [DONE]', None),
    (0, "", "timeout"),
])
def test_protocol(status, text, error):
    async def handler(request):
        if not status:
            await asyncio.sleep(1)
        return httpx.Response(status, text=text)

    async def invoke():
        async with httpx.AsyncClient(base_url="http://lab.invalid",
                                     transport=httpx.MockTransport(handler)) as client:
            return await lab.sample(client, "local-npu", 0, .05, False)

    row = asyncio.run(invoke())
    assert row["error"] == error
    assert row["correct"] == (error is None)
    if error is None:
        assert 0 <= row["ttft_ms"] <= row["elapsed_ms"]


def test_summary():
    rows = [dict(error=None, correct=i <= 10, chars=2, elapsed_ms=i, ttft_ms=i/2)
            for i in range(1, 21)]
    rows.append(dict(error="timeout", correct=False, elapsed_ms=999))
    result = lab.summarize(rows, 2)
    assert result == dict(success=20, errors=1, accuracy=10/21, requests_s=10, chars_s=20,
                          e2e_ms=dict(p50=10, p95=19), ttft_ms=dict(p50=5, p95=9.5))
    assert lab.summarize(rows[-1:], 1)["e2e_ms"]["p50"] is None


def test_tcp_gateway_timing():
    report = asyncio.run(lab.run(SimpleNamespace(
        port=None, synthetic_tcp=True, models=lab.MODELS, repeat=1,
        concurrency=2, timeout=5, nvidia=False)))
    assert report["mode"] == "synthetic-gateway-tcp"
    assert {k: v["requests"] for k, v in report["mock_routes"].items()} == {
        "L0": 2, "L1_OV": 2, "L2": 2}
    assert [group["requested"] for group in report["groups"]] == list(lab.MODELS)
    for group in report["groups"]:
        assert group["device"] is None
        assert sorted(row["case"] for row in group["samples"]) == [0, 1]
        for row in group["samples"]:
            assert row["correct"] and row["error"] is None
            # Empty deltas precede a 40 ms gap. DONE follows a 60+ ms gap.
            assert 30 <= row["ttft_ms"] <= row["elapsed_ms"] - 40


def test_tcp_half_utf8_empty_and_timeout(monkeypatch):
    class Scenario(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b'data:\n\ndata: {"choices":[{"delta":{"content":""}}]}\n\n'
            if scenario == "stall":
                await asyncio.sleep(.5)
            yield b"data: [DONE]\n\n"

    def respond(request, paced):
        assert paced
        stream = lab.Fragments("猫") if scenario == "utf8" else Scenario()
        return httpx.Response(200, stream=stream)

    monkeypatch.setattr(lab, "remote", respond)

    async def invoke():
        with lab.gateway(None, True) as (options, _):
            async with httpx.AsyncClient(**options, trust_env=False) as client:
                assert (await client.get("/sys/health")).status_code == 404
                assert (await client.post("/v1/chat/completions", json={})).status_code == 403
                content, first = await lab.stream(client, "remote-gpu", lab.CASES[0][0],
                                                  lab.perf_counter())
                assert content == "猫" and first >= 30
                nonlocal scenario
                for scenario, expected in [("empty", "ValueError"), ("stall", "timeout")]:
                    row = await lab.sample(client, "remote-gpu", 0, .2, False)
                    assert row["error"] == expected and row["ttft_ms"] is None

    scenario = "utf8"
    asyncio.run(invoke())
