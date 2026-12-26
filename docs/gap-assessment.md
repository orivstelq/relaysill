# Investigation workflow assessment

Scope is the public v0.1.0 commit 8a19bcd. Comparisons use published product material and screenshots. They describe workflow coverage. No vendor system was timed or licensed for testing.

| Reference and observed interaction | Relaysill at baseline | V1 acceptance test |
| --- | --- | --- |
| [SAP IBP visibility](https://www.sap.com/products/scm/integrated-business-planning/features/supply-chain-visibility.html) connects alerts with related views and response guidance. | A disruption links at most 20 example orders. Analysts lose the filtered queue on drill-down. | Follow a supplier through dated lots, pool and order to customer. Return to the selected row with filters intact. |
| [Maestro](https://www.kinaxis.com/en/solutions/platform) supports alternative plans. See [Maestro S&OP](https://www.kinaxis.com/sites/default/files/resources/Kinaxis-Brochure-Sales-and-Operations-Planning.pdf) and the earlier [RapidResponse scorecard, figure 6](https://www.kinaxis.com/sites/default/files/resources/CapacityPlanning_ebook-2018.pdf#page=16) for comparative review. | The engine already calculates one collective restoration. It cannot isolate a single lot. | Compare a bounded change with the identical baseline by line and pool. Reset leaves observations untouched. |
| [Oracle exception definitions](https://docs.oracle.com/en/cloud/saas/supply-chain-and-manufacturing/26a/faspf/predefined-supply-planning-exceptions.html) distinguish cause and object. The [Redwood screenshots](https://docs.oracle.com/en/cloud/saas/readiness/scm/25b/sop25b/25B-sales-ops-wn-f36762.htm) show contextual filtering and navigation to supply and demand. | Category and title search work. Summary totals ignore filters. The detail omits the running balance. | Reconcile filtered counts and inspect earlier demand, exclusions and remaining units without changing time. |
| [ERPNext stock reconciliation](https://docs.frappe.io/erpnext/stock-reconciliation) shows warehouse and item context at a posting time. | Counts within 24 hours raise a variance. There is no pool ledger. | See both timestamps, signed difference and original records. Record a recount proposal without posting stock. |
| [Airbyte connection history](https://docs.airbyte.com/platform/cloud/managing-airbyte-cloud/review-connection-timeline) separates sync outcomes and errors. | Transactional pages survive interruption. A partial last line looks caught up. The page budget result is transient. | Distinguish empty, incomplete and failed polls after restart. Show last good position separately from freshness. |

## Engineering findings

The repository contains independent file, read-only SQLite and HTTP readers, crosswalk validation, original JSON plus normalized observations, unique event identities and quarantine digests. A page uses an immediate transaction for inserts and cursor advancement. Replay ranks effective time, source rank, source name and position after a receipt cutoff. Receipt order and recording time have different meanings.

The deterministic allocator subtracts full open demand including debt. Received, delayed, cancelled and past arrivals stay out. Inventory and inbound completeness depend on the publisher. Missing stock uses a provisional zero. The browser presents a compressed explanation. Cases retain the opening pin and journal, with a unique active key, role checks and version checks. The proposal has no separate evidence checkpoint. The Flask session boundary excludes support and finance by default. Explicit origin checking, restart-visible poll status, validated restore and a supervised demo are missing.

## Reproduction before changes

Apple M2, 8 GiB, macOS 27.3, Python 3.12.16, SQLite 3.54.1. Locked sync and all 17 tests passed including the independent 240-workload oracle. The unchanged default benchmark rebuilt five databases of 5,000 observations, discarded one warm-up query per database and timed ten more per database. It retained its original nearest-index percentile convention.

| Synthetic run | Median events/s | Snapshot + detection P50 / P95 ms | TP / FP / FN on 1,000 lines |
| --- | ---: | ---: | ---: |
| [Published](benchmark-darwin-arm64.json) | 32,485 | 29.032 / 31.796 | 334 / 0 / 0 |
| [Reproduction](baseline-v0.1.0-rerun.json) | 29,910 | 30.458 / 34.040 | 334 / 0 / 0 |

The slower rerun predates engineering changes. Neither run measures operational prediction accuracy, user latency or sustained capacity.

## Delivered scope in 1.0.0

The selected finding now stays beside the filtered queue on wide displays. Operators can trace each pool through the allocation sequence, inspect dated variance evidence, compare a single hypothetical change, export the supporting sample and review a separate proposal snapshot. Source administration distinguishes incomplete, failed, empty and overdue polls. The public recording exposes pre- and post-correction evidence without any application server.

Limits remain deliberate. This desk does not schedule production, infer causal responsibility, post transactions, optimize inventory, monitor a distributed fleet or certify the underlying records. Supplier alerts retain bounded samples. The full pool ledger shows open demand and the related supplier receipts.
