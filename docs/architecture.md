# Architecture and design decisions

The service has two entry points. `sync` translates configured upstream records and commits them to SQLite. `serve` reconstructs a point-in-time view for analysts and records decisions. The two processes share a local WAL database. External systems are read-only from Relaysill's point of view.

## Assessment

Supply and demand share a canonical SKU and site. Walk open lines in due-date and ID order. Begin with the latest book balance. Add confirmed inbound when it can reach the site by a line's due date. Future confirmed stock with a missing supplier or an active disruption stays out of available supply. Subtract earlier line demand, including unfilled backlog, before allocating to later lines. Overdue open lines raise exceptions even with enough current stock. A separate pass reports differences between book quantities and physical counts recorded within 24 hours of each other.

For collective supplier exposure, repeat the running calculation with blocked receipts included on their stated date. A reduction in uncovered units under this counterfactual links the order to eligible blocked receipts in the pool. Treat this as possible exposure across those suppliers. The algorithm does not apportion causality or promise recovery. Supplier alerts retain up to 20 affected order links, and order evidence retains bounded samples of matching receipts and earlier orders. Replay the snapshot and inspect the source data for a full accounting.

Treat missing stock as unconfirmed availability and emit a separate quality exception. No fuzzy matching occurs. Integrators must verify the crosswalk and feed completeness, particularly when order IDs and dated lot IDs come from separate systems. Financial and support records are associated with canonical order IDs and only appear in a permission-checked context panel. Default risk calculations do not use restricted records.

## Why local SQLite

A broker could accept higher ingest volumes and multiplex many connectors. It would still require coordination between a consumed offset and a downstream write, and it would add a deployment dependency. SQLite gives page-level atomicity and an indexed snapshot query on a single host. Support is limited to 30,000 canonical entities per requested snapshot. Historical query cost grows with retained observations. Segment workloads into separate operational scopes only when their demand and supply are independent.

A graph database could model arbitrary network depth. The product's assessed edges are known: independent suppliers, inbound lines, SKU/site pools, order lines and their customers. Typed joins and deterministic sorted allocation make those calculations reproducible. The product does not optimize substitutions or make upstream planning decisions.

## Evidence layers

Cases are conventional relational state. A status change and its journal record commit inside the same write transaction. The opening snapshot remains available after newer data or a case decision changes. Observation provenance distinguishes source position, effective time, recording time and actual receipt order. The application offers read-only JSON routes for exception and evidence consumers with the same session controls as the browser.

Sources and product research: [Airbyte incremental deduplication](https://docs.airbyte.com/platform/using-airbyte/core-concepts/sync-modes/incremental-append-deduped), [GS1 EPCIS](https://ref.gs1.org/guidelines/epcis-cbv/2.0.0/), [SQLite WAL](https://sqlite.org/wal.html), [ERPNext stock differences](https://docs.frappe.io/erpnext/item-dashboard-stock-does-not-match-the-stock-ledger-or-stock-balance-report), [Odoo replenishment policies](https://www.odoo.com/documentation/saas-18.2/applications/inventory_and_mrp/inventory/warehouses_storage/replenishment/reordering_rules.html).

## Ledger and scenarios

Rule 1 uses outstanding quantities. A partial shipment or partial delivery replaces the outstanding amount for the same identity. Do not mix original and remaining demand. Count each physical lot under one source identity. A publisher must remove received units from confirmed inbound before including them in stock. Received, delayed, cancelled and past-due inbound are excluded. A confirmed lot arriving exactly at the snapshot boundary remains eligible by contract only if unbooked. The desk cannot infer whether different identifiers represent the same goods. A delayed lot needs a new confirmed observation and date.

For each line, subtract cumulative prior requests from book stock plus eligible arrivals by its due date. Negative availability is prior debt. Allocate the lesser of requested units and nonnegative availability. Subtract the full request to project the next balance. Overdue demand uses current stock and remains an exception even when covered. Missing balances provisionally contribute zero. A balance older than 24 hours is flagged and retained. Count variance requires both records within 24 hours of each other.

Scenarios change a single future confirmed lot or add one hypothetical quantity of 1 to 1,000,000 whole units. Restoration applies only to the selected blocked lot. A date change retains supplier status. The baseline and variant run through the same allocator in memory. The returned JSON includes the effective instant, cutoff, rule, snapshot digest and definition. The digest covers normalized winning operational observations and provenance. Re-run in the same workspace to reproduce it.

The exception export includes the bounded supporting sample and original JSON values, without financial or support records. Verify its payload with `hashlib.sha256(json.dumps(bundle["payload"], ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode()).hexdigest() == bundle["sha256"]`. This detects accidental changes. An OS administrator can rewrite the database and recompute a digest.

Queue filters combine exact canonical fields with a case-insensitive title or ID search. Related pool matches show associations, including excluded lots. They do not imply supplier causality. Priority puts overdue demand first, then high exposure or shortage, then remaining findings. Earlier due times, larger uncovered quantities and stable keys break ties. Poll and case status are live overlays on frozen operational rows. Refreshing those filters can change membership.
