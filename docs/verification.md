# Verification

From the source archive, install Python 3.12 with uv and use `uv sync --locked`.

```sh
uv run --locked ruff check src tests scripts
uv run --locked ruff format --check src tests scripts
uv run --locked pytest -q
uv run --locked python scripts/benchmark.py
```

The tests use real SQLite files, the source contract over loopback HTTP, and a separate process that terminates between writing a page and advancing its checkpoint. They also cover late and duplicate observations, permission boundaries, CSRF, case conflicts, independent approval, malformed data and restore verification. The allocation oracle consumes units individually in chronological order for 240 generated workloads.

For Chromium verification, use Node 24 or newer and install the test packages with `npm ci`. Run `npx --no-install playwright install chromium` if the shared Playwright cache lacks the browser. On a computer with an existing Chrome installation, set `RELAYSILL_CHROME` to its executable and run `npm run browser`. The runner launches isolated services, generates temporary test accounts, records screenshots locally, and checks ten views with axe's WCAG A/AA rules. The scenario covers an analyst and a separate reviewer, a disconnected API feed, evidence, empty results and replay. Automated checks cover a subset of accessibility. The flow is usable with native keyboard controls.

## Benchmarks

The workload generator creates one SKU, supplier, inbound lot, order and pair of stock observations per group. Every third supplier is disrupted. The labeled baseline is the arithmetic shortage for its isolated SKU. Assertions compare observed order alerts with the complete set of labels. The independent randomized unit reference covers interacting orders, backlog and mixed arrival dates. These datasets are synthetic and shipped as source generators under this project's license.

The default benchmark rebuilds SQLite five times with 5,000 observations per run. It measures ingestion, then takes one untimed snapshot and ten timed snapshots per database. It includes SQLite reconstruction and allocation. It excludes browser rendering, upstream transfer and real decision latency. No samples after warmup are discarded. [Recorded run](benchmark-darwin-arm64.json)

## Version 1 measurements

The [published run and baseline reproduction](gap-assessment.md) use the same benchmark as the [1.0.0 run](benchmark-v1.json). Measurements on the 8 GiB M2 with macOS 27.3, Python 3.12.16 and SQLite 3.54.1 include all 50 timed query samples.

| Build | Median observations/s | P50 ms | P95 ms |
| --- | ---: | ---: | ---: |
| Published 0.1.0 on macOS 27.2.1 | 32,485 | 29.032 | 31.796 |
| 0.1.0 rerun | 29,910 | 30.458 | 34.040 |
| 1.0.0 candidate | 31,727 | 24.284 | 27.226 |

The new candidate ingested more slowly than the original published number and faster than the same-host rerun. The engine decodes selected SQLite columns directly instead of materializing a second row dictionary. No cross-request cache is involved. Poll state and anchors add writes. These timings include machine variance and do not establish a general speedup.

All three label comparisons returned 334 true positives and zero false positives or negatives on 1,000 synthetic order lines. The [frozen criteria](qualification.md) also exercise 240 original and 600 fresh workloads against an independent token allocator, including 9,000 new lines and 9,000 hypothetical comparisons. Exact agreement on supported examples cannot establish real-world prediction accuracy.

Run `uv run --locked python -m scripts.profile_desk` for the [larger workload](profile-v1.json). It uses 1,000 SKU/site pools, each with one vendor, one balance, three lots and 25 competing lines. Three passes append complete revisions. Each distribution uses one warm-up and ten timed samples, with the benchmark's nearest-index convention.

| Operation | P50 ms | P95 ms |
| --- | ---: | ---: |
| Rebuild 30,000 entities from 30,000 rows | 120.62 | 128.70 |
| Rebuild from 60,000 rows | 142.45 | 147.10 |
| Rebuild from 90,000 rows | 160.20 | 165.14 |
| Assess 25,000 open lines on an existing snapshot | 49.99 | 61.14 |
| Rebuild, assess and filter one SKU | 276.22 | 286.82 |
| Empty restart poll | 1.34 | 3.07 |
| Local metadata transaction | 0.48 | 0.56 |
| Pending cases at offset 2,500 of 20,000 mixed cases | 0.57 | 0.70 |
| Concurrent poll and register read | 2.26 | 3.20 |

The process peaked at 148,668,416 bytes RSS. The database occupied 60,399,616 bytes after close. The ranked snapshot scans the covering state index and fetches winners by row ID. The case register uses the status and ID index. History increases storage and reconstruction time. The 30,000-entity ceiling remains in place. A single fresh database and app factory startup took 6.15 ms excluding interpreter initialization.

One scripted cached installation on this Mac took 0.64 seconds through first case creation, including 0.50 seconds for the supervised process startup and sync. Python, uv, release files and dependency cache were already local. This excludes downloads and human interaction. Reproduce with `python scripts/first_run.py DIRECTORY` against a directory containing the wheel and runtime manifest.

## Release checks

Use `node scripts/public.mjs` to test the recorded site locally or append its HTTPS project URL with a trailing slash to test the published copy. Both browser suites cover 375, 768, 1024, 1440 and 1920 pixels. The static site has three additional axe checks. The recorded demo uses the original Northline sources with both deliveries of stock-02 delayed until the second snapshot. Generate a new isolated recording with `uv run --locked python -m scripts.record_demo`. Recording times and receipt order belong to the recording itself.

The first browser run rejected local sign-in under the old no-referrer setting. Sending referrers only within the same origin resolved this and the explicit foreign-origin test remains in place. No static type checker is configured. Runtime dependency scanning uses pip-audit on the hashed export. npm audit covers browser tooling. Review secret scanner findings against the synthetic invalid URL in the connector rejection test.

To rehearse migration, install the verified original and new wheel into different environments, then call `python scripts/upgrade_smoke.py OLD_CLI NEW_CLI NEW_DIRECTORY` with absolute executable paths. The rehearsal preserves the old backup and verifies the migrated and restored copies with 22 observations, three cursors, two accounts, a case, three decisions and a no-op resync.

## Verify a release bundle

Download all named release assets including the SBOM and verification record. Use the uploaded Python source distribution for installation. Run `shasum -a 256 -c SHA256SUMS`. Extract the source archive and install into a fresh environment using the locked requirements. Run the smoke script from outside the source directory:

```sh
uv venv --python 3.12 ./clean
uv pip sync --python ./clean/bin/python --require-hashes ./relaysill-runtime.txt
uv pip install --python ./clean/bin/python --no-deps ./relaysill-1.0.0-py3-none-any.whl
./clean/bin/python ./relaysill-1.0.0/scripts/install_smoke.py
```

The installed package test runs the real distributor API, a source sync, backup, login and the alert API. It rejects an editable package leaking in from the original checkout. The tag points to the source used to build the wheel.
