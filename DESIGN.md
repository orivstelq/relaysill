# Relaysill investigation desk

Revision 1 · Proposed for explicit approval

An operator should be able to answer three questions from one selected line. Which promise is short? What evidence made it short? What would change if one receipt arrived? Keep the selection, time and source limitations visible through review.

The [workflow assessment](docs/gap-assessment.md) links the vendor documentation and screenshots behind these choices. All interface assets will come from Relaysill.

## Workspace

Use a full-width warm paper surface. A 48px horizontal bar starts with the workspace name in plain text, followed by Overview, Exceptions, Supply and demand, Suppliers, Scenarios, Cases, Sources and replay, and Settings. Show the operator and sign-out at the end. Collapse secondary links into a labeled menu when they stop fitting. Use a thin accent underline for the active destination. No logo.

Open on Exceptions. Under navigation, a compact scope line shows Current or Replay, effective UTC time, receipt cutoff, rule version and freshness. Refresh explicitly returns to current data. Selecting a row freezes both time coordinates. Preserve the URL, filter values, page, sort and return focus on drill-down. Case state and connector health are labeled as live when inspecting history.

At 1440px use 24px gutters, an approximately 56% queue and 44% inspector separated by a 1px rule. The inspector starts at the same height as the queue header. Avoid boxes around subsections. Use heading, spacing and a rule between related groups. The selected order in Northline illustrates the information hierarchy below.

```text
Exceptions      7 matches                  Order SO-4817          Open case
Search     Type     More filters           Sterling Maintenance · HX90 / north-dc
Object        Reason       Short   Case    30 of 50 units uncovered
SO-4812       Overdue          0   —       Book stock                  30
SO-4817       Shortage        30   —       Earlier open demand        −10
SO-4826       Shortage        35   —       Eligible by due date         0
                                           Allocated                   20
                                           PO-7714 · 90 excluded · disrupted
                                           Inspect evidence   Compare supply
```

The sketch is an excerpt from the synthetic scenario. Use live data for every value and show units only in a named SKU context.

## Type, color and geometry

| Token | Value | Use |
| --- | --- | --- |
| Paper / surface / inset | #F6F5F0 / #FFFFFF / #ECEDE7 | Canvas, data rows, headers and hover |
| Ink / muted | #202922 / #505C54 | Text and secondary labels |
| Accent / pressed / selection | #006453 / #004939 / #E1F1EA | Links, primary action, selected row with 3px leading line |
| Rule / control edge | #D5D9D2 / #78847B | Separators and interactive boundaries |
| Warning / ground | #794500 / #FFF2D6 | Incomplete or aging evidence |
| Error / ground | #962F25 / #FCEDE9 | Failed poll, blocked review or invalid input |
| Focus | #006453 | 3px outline with 2px white separation |

Use system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif. Body and inputs 16/24, table and navigation 14/20, metadata 13/18, section 18/24, page 24/32, public headline 40/46 (32/38 on phones), all in px equivalents expressed in rem. Weight 400 for data, 600 for controls and headings, 700 for the main finding. Use ui-monospace, Menlo, Consolas, monospace for identifiers, timestamps and JSON. Right-align quantities and use tabular numerals. Keep prose at 66ch.

Spacing steps are 4, 8, 12, 16, 24 and 32px. Rows start at 40px with 8px vertical and 12px horizontal padding. Controls have 4px corners, tables and panels square corners, borders 1px. No gradients, shadows, illustrations or decorative status marks. Use one filled action per decision area.

## Investigation behavior

- **Overview** links scoped exception counts, distinct affected orders, pending reviews and feed status to the corresponding lists. Group short units by SKU and site. List recent operational receipts by receipt number. Keep restricted kinds out.
- **Exceptions** supports text search and type, supplier, SKU, site, order, customer, due date, case state and freshness filters. Show applied criteria, clear and matching counts. Prioritize overdue lines, then current exposure and shortages, with earliest due date, larger shortfall and stable object key as tie breakers within groups. Explain the sort. Use 25 rows per page. Label missing balances as uncertain. Failures leave committed rows visible with a warning.
- **Inspector** starts with object, customer, due time, shortfall and reason. Follow with the calculation, related orders, suppliers and linked cases. Evidence expands to paired normalized and original JSON with source, rank, position, receipt, effective and recorded time. Never preload privileged context. Open case carries the exact pin.
- **Supply and demand** opens on the selected SKU/site. Show book quantity beside physical count, signed difference and timestamps. A dated ledger lists lot, supplier, eligibility or exclusion, prior demand, debt, requested, allocated, short and projected balance. Each quantity traces to evidence. Received units appear only through book stock.
- **Suppliers** puts current status and its source above a table of lots, pools, lines and customers. Separate observed disruption from calculated shortage and collective possible exposure. A link selects one lot for comparison.
- **Scenarios** fixes the baseline above one change at a time. Restore a blocked receipt, change arrival, exclude a receipt or add hypothetical dated units. Compare line-level baseline, hypothetical and signed difference for allocation, uncovered units and projected balance. Show remaining shortages, assumptions and a reproducible definition. Reset clears the hypothesis. No upstream actions.
- **Cases** separates open, pending review, approved and resolved work. Show the immutable opening evidence, subsequent evidence and dated journal with actor and revision. Give owners note, proposal and reported disposition controls as permitted. Show reviewers the submitted evidence and any change since submission. Block stale approval and allow return with a reason. Distinguish approval from reported external execution. Reopening preserves history.
- **Sources and replay** exposes effective UTC and receipt cutoff inputs, replay, return to current and evidence download. Admins can inspect adapter, attempt, success, cursor, accepted, duplicates, quarantine, last observation, incomplete state and safe error details. Successful empty polls and failed polls use separate text. Show recovery guidance without editable targets.
- **Settings** lists account role, diagnostics and applicable local account, backup and restore instructions. Keep privileged configuration in the CLI.

## Public pages

Use a plain Relaysill text link, Overview, Interactive Demo, Documentation and GitHub. Lead with “Investigate supply disruptions.” Explain the evidence and review workflow in two lines. Place Try Demo and Install beside a genuine final inspector screenshot. Follow with a compact walk from receipt to decision, tested installation and links to methodology, limitations and releases. Use project-relative links throughout.

The static Northline Spares demo uses the desk layout and a persistent “Synthetic · Recorded snapshot” label. Start at Hazel Toolworks. Let visitors filter and follow SO-4817, inspect the variance, compare recorded supply changes, replay a late correction, inspect the interrupted feed and read the independent decision. Present only engine-generated variants. A separate simulated review accepts Approve or Return in memory. Reset restores the initial selection, snapshot and decision. No login, remote calls or authoritative writes.

## Responsive and accessible operation

At 1920px give the ledger more columns. At 1440px retain both panes. From 1024 to 1279px use a reduced queue alongside detail, moving secondary fields into the inspector. Below 1024px switch to list then detail with a return link. At 768px keep comparison columns together. At 375px use 12px gutters, stack label and value pairs, put the finding and evidence first, and repeat row labels for comparisons. Wrap long IDs and JSON. Limit horizontal scrolling to labeled wide tables.

Use semantic headings, landmarks, a skip link, native forms, table captions, scoped headers and keyboard-operable links. Focus the selected heading on navigation and restore the initiating link on return. Maintain visible focus and at least 44px coarse-pointer targets. Underline links. Pair color with text. Target WCAG AA contrast. Use 150ms ease-out for selection and disclosure color changes with no navigation delay. Disable transitions under reduced motion.

Announce result counts and busy states politely. Show a specific empty reason and clear filters, retry for unavailable data, inline field errors and a focused error summary for rejected forms. Preserve entered nonsecret values when safe. Verify each target width, keyboard flow, zoom, long identifiers, contrast and reduced motion with rendered screenshots and accessibility tests.
