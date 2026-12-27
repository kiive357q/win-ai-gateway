"""Open-loop synthetic acceptance trace through the isolated TCP gateway."""
import argparse
import asyncio
import json
import math
from collections import Counter
from time import perf_counter
from unittest.mock import patch

import httpx

import lab

# Model, intended tier, prompt, exact response. The synthetic pipes replay answers.
TASKS = (
    ("local-npu", "L0", "Classify this ticket as NET or APP. DNS lookup timed out. Label only.", "NET"),
    ("local-smart", "L1_OV", "Extract only the invoice ID from: paid invoice B17 on March 2.", "B17"),
    ("remote-gpu", "L2", "Return only the median duration in ms for [31, 18, 47, 22, 20].", "22"),
    ("local-smart", "L1_OV", "HTTP 429: answer Y if retry with backoff is appropriate, else N.", "Y"),
)
# Relative arrival, inclusive latency budget, task index
PLAN = ((0, 300, 0), (0, 350, 1), (0, 300, 2), (0, 250, 3),
        (5, 400, 2), (5, 400, 0), (10, 500, 1), (10, 350, 3),
        (20, 450, 0), (20, 450, 2), (30, 600, 1), (30, 500, 3),
        (250, 600, 2), (275, 700, 0), (300, 850, 1), (350, 900, 3))


def trace():
    for i, (offset, budget, task) in enumerate(PLAN):
        model, tier, prompt, expected = TASKS[task]
        yield dict(id=i, arrival_ms=offset, deadline_ms=offset+budget, model=model,
                   planned_route=tier, prompt=prompt, expected=expected)


def finish(row, now, result=None, error=None):
    row["end_ms"] = now
    row["completion_ms"] = None if error else now
    row["e2e_ms"] = None if error else now-row["arrival_ms"]
    row["correct"] = not error and result.strip() == row["expected"]
    row["outcome"] = error or ("wrong" if not row["correct"] else
                               "late" if now > row["deadline_ms"] else "on_time")
    return row


def summary(rows):
    counts = Counter(r["outcome"] for r in rows)
    values = sorted(r["e2e_ms"] for r in rows if r["completion_ms"] is not None)
    return dict(attempts=len(rows), outcomes=dict(counts),
                accuracy=sum(r["correct"] for r in rows)/len(rows),
                on_time_correct_rate=counts["on_time"]/len(rows),
                completions=len(values),
                completion_only_e2e_ms={
                    f"p{p}": values[math.ceil(len(values)*p/100)-1] if values else None
                    for p in (50, 95)})


async def replay(send, cap, cutoff=3000, clock=perf_counter, sleep=asyncio.sleep):
    slots = asyncio.Semaphore(cap)
    origin = clock()
    active = peak = 0

    def now():
        return (clock()-origin)*1000

    async def attempt(row):
        nonlocal active, peak
        arrival = row["arrival_ms"]
        while now() < arrival:
            await sleep(max(0, arrival-now())/1000)
        row.update(ready_ms=now(), dispatch_ms=None, actual_route=None,
                   first_token_ms=None, ttft_ms=None, service_ttft_ms=None)
        stop = arrival + cutoff
        try:
            await asyncio.wait_for(slots.acquire(), max(0, stop-now())/1000)
        except asyncio.TimeoutError:
            row["queue_ms"] = now()-arrival
            return finish(row, now(), error="queue_timeout")
        active += 1
        peak = max(peak, active)
        try:
            dispatch = now()
            row["queue_ms"] = dispatch-arrival
            if dispatch >= stop:
                return finish(row, dispatch, error="queue_timeout")
            row["dispatch_ms"] = dispatch

            def first(ms):
                row.update(service_ttft_ms=ms, first_token_ms=dispatch+ms,
                           ttft_ms=dispatch+ms-arrival)

            try:
                result = await asyncio.wait_for(
                    send(row, origin+dispatch/1000, first), (stop-dispatch)/1000)
                end = now()
                if end > stop:
                    return finish(row, end, error="timeout")
                return finish(row, end, result)
            except (asyncio.TimeoutError, httpx.TimeoutException):
                error = "timeout"
            except httpx.HTTPStatusError as exc:
                error = f"http_{exc.response.status_code}"
            except httpx.RequestError:
                error = "transport"
            except (ValueError, IndexError, TypeError, KeyError, AttributeError) as exc:
                error = "incomplete" if str(exc) == "incomplete SSE" else "invalid_stream"
            return finish(row, now(), error=error)
        finally:
            active -= 1
            slots.release()

    rows = await asyncio.gather(*(attempt(row) for row in trace()))
    return dict(mode="synthetic-gateway-tcp", trace_version=1, cap=cap, peak=peak,
                cutoff_ms=cutoff, samples=rows, summary=summary(rows))


async def run(cap):
    with patch.object(lab, "CASES", tuple(t[2:] for t in TASKS)), lab.gateway(None, True) as (opts, state):
        async with httpx.AsyncClient(**opts, trust_env=False) as client:
            async def send(row, start, first):
                text, _ = await lab.stream(client, row["model"], row["prompt"], start, first)
                return text

            report = await replay(send, cap)
            report["observed_gateway_tiers"] = state.telemetry.snapshot()["by_tier"]
            return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cap", type=int, choices=(4, 8), default=4)
    print(json.dumps(asyncio.run(run(parser.parse_args().cap)), indent=2))
