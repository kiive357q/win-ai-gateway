# Heterogeneous inference lab handoff

Independent clone from origin/main b71d494f2ef5882423fe22a0a000f08711e2eab3.
Only run lab.py as a standalone process. Offline mode patches the gateway
module's HTTP client for the duration of the run. Default mock-asgi has no service startup, device
probe, user config, background tasks, upstream calls or model downloads.

## Reproduce in PowerShell from repository root

Tested with Python 3.12.12 and uv. Use a fresh pytest temporary directory.

```powershell
$env:UV_CACHE_DIR=".cache/uv"
uv venv --python 3.12 --no-python-downloads .cache/test
uv pip install --python .cache/test fastapi==0.168.5 httpx==0.29.0 psutil==7.2.2 pytest==9.2.0 uvicorn==0.58.0
$env:PYTHONPATH="src"
.cache/test/Scripts/python -m pytest -q --basetemp=".cache/test-$([guid]::NewGuid())"
.cache/test/Scripts/python lab.py --repeat 10 --concurrency 2 --nvidia > .cache/report.json
```

The optional --nvidia invokes local nvidia-smi. Omit it for portable runs.

## Interpretation of JSON schema 1

Each requested model runs sequentially as a group of concurrent workers cycling
the two synthetic prompt/answer pairs. Includes cold requests. Worker count
is an upper bound, not measured simultaneous hardware execution. Rows in
completion order carry zero-based case, elapsed_ms, first nonempty SSE content
latency ttft_ms, output chars, error and exact trimmed correctness. Requires
[DONE]. Timeout covers the whole client exchange and cannot stop server work.
Nearest-rank p50/p95 use successful responses only. Errors count against
accuracy. requests_s and chars_s divide successful totals by group wall_s.
No tokenizer estimate. client_rss_bytes and optional host_nvidia are before
and after snapshots, not peaks, energy or inference-attributed power.
Null means unavailable. Inspect errors even on CLI exit zero.

mock-asgi executes POST /v1/chat/completions through create_app with fake
local generators and a mocked L2 HTTP transport. mock_routes comes from
gateway telemetry. ASGI buffers SSE so TTFT is null. Synthetic answers are built into the mocks.

## Device validation pending

Only after confirming an authorized free isolated test gateway, its downstream
destinations and absence of production side effects, supply
--authorized-isolated-free-port PORT --models local-npu local-smart remote-gpu
(select only approved aliases). Loopback HTTP only, proxies and redirects off.
live-unverified uses the same synthetic tasks. Record gateway revision,
model hashes, drivers, cold/warm state and independent per-request telemetry
alongside each report before comparing hardware. device stays null because
aliases can escalate from L0, fall back from offline L2 to L1_OV, or switch
devices. Verify L2 on the remote host. Use synchronized external meters for
NPU/iGPU/LAN power. No live requests were made in this handoff.

## Streaming validation over loopback

Run from the same environment as above. Keep the ASGI
report in .cache/report.json separate from the new synthetic network report.

```powershell
$env:PYTHONPATH="src"
.cache/test/Scripts/python lab.py --synthetic-tcp --repeat 3 --concurrency 2 > .cache/stream.json
```

Mode synthetic-gateway-tcp binds Uvicorn to 127.0.0.1 port 0, accepts only
fixture chat requests, disables lifespan/background probes and closes on exit.
The live port option is mutually exclusive. The real create_app chat handler
streams queued callback deltas on L0 and L1_OV, and forwards aiter_bytes on L2.
Only generators and the upstream HTTP transport are simulated. No model runs.
mock_routes records actual gateway tier counts. device remains null.

Timing starts before HTTP dispatch and includes scheduling, connections and
slot contention. HTTPX reassembles UTF-8 lines. TTFT stops at the first
decoded nonempty delta.content in a single-line data field. Headers, comments,
empty data and role-only deltas do not count. E2E requires [DONE]. A failed
sample has null TTFT. This measures client-visible content, not tokenizer IDs.
The fixture waits 40 ms before completing the first content and 60 ms after
each character. L2 additionally splits each character event and [DONE].
Local slots serialize generation under their locks. Differences across
these scripted timings cannot rank devices.

14 Python tests passed including TCP timing before DONE, fragmented UTF-8,
empty streams, timeout, route counters and endpoint restrictions.

## Fixed arrival acceptance trace v1

Use the Python environment from the setup above, from the repository root.
Run each cap in a fresh process. Both replay the same 16 scheduled requests
through the isolated synthetic TCP gateway. No live port option exists here.

```powershell
$env:PYTHONPATH="src"
.cache/test/Scripts/python arrival.py --cap 4 > .cache/arrival4.json
.cache/test/Scripts/python arrival.py --cap 8 > .cache/arrival8.json
```

TASKS and PLAN in arrival.py pin prompts, model aliases, answers, tier intent,
offsets and budgets. All tasks are scheduled upfront. Only client dispatch
is limited by the semaphore. peak counts occupied slots. Times use monotonic
milliseconds from one origin. ready_ms marks scheduler wakeup. queue_ms
includes wakeup lag and slot waiting from arrival_ms to dispatch_ms (or
queue expiration). service_ttft_ms starts at dispatch and includes network
and gateway waiting. ttft_ms starts at scheduled arrival. first_token_ms
records first content even if a subsequent timeout prevents completion.
completion_ms requires a valid stream through DONE. end_ms includes failures.

on_time_correct_rate divides exact trimmed answers completed by deadline_ms
(inclusive) by all scheduled attempts. Correct late results count for accuracy
only. Wrong answers take precedence over lateness. A separate 3000 ms cutoff
from arrival bounds queue and client waiting. Client timeout cannot guarantee
server cancellation. See outcomes for queue_timeout, timeout, HTTP, transport,
invalid_stream and incomplete failures. completion_only_e2e_ms uses nearest
rank over completed responses including wrong and late answers, excluding
errors. With no completions both percentiles are null and both rates zero.

planned_route is intent. actual_route stays null without request correlation.
observed_gateway_tiers is aggregate gateway telemetry at snapshot time and
can omit unfinished work. Synthetic answers and scripted delays validate
measurement only. No hardware performance, model quality or power measured.
