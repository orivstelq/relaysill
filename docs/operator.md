# Operator guide

## First run

Follow the [installation steps](../README.md#first-investigation) for a supervised sample outside the repository. The launcher creates an owner-only training directory, generates unique local credentials, starts an isolated distributor on an available loopback port, loads all three sources and serves the console on 127.0.0.1:8021. Select another console port with `demo DIRECTORY --port 8023`. Ctrl-C stops both services. Do not reuse training credentials or configure an operational database as a demo source.

## Operational workspace

Activate the installed environment with `. .venv/bin/activate`. Use a protected local directory and a private account. Start with an unused database path.

```sh
relaysill --db desk.sqlite init
relaysill --db desk.sqlite user-add avery analyst
relaysill --db desk.sqlite user-add robin approver
relaysill --db desk.sqlite user-add jordan admin
relaysill validate sources.json
relaysill --db desk.sqlite doctor --config sources.json
relaysill --db desk.sqlite sync sources.json
relaysill --db desk.sqlite serve
```

Each user command prompts for a password. Validate checks syntax without opening targets. Doctor checks integrity, permissions, existing contracts, local file presence and credential availability. Sync establishes actual connectivity. Use the [source contract](connectors.md) and compare totals with upstream owners. Keep configuration outside the repository.

## Upgrade from 0.1.0

Stop the old console and sync process. Use the old installation to create a backup. Preserve it and the source configuration before upgrading.

```sh
relaysill --db desk.sqlite backup before-v1.sqlite
```

Install 1.0.0 into a separate environment. First test recovery against the backup with the new executable.

```sh
relaysill --db rehearsal.sqlite restore before-v1.sqlite
relaysill --db rehearsal.sqlite doctor --config sources.json
relaysill --db desk.sqlite migrate
relaysill --db desk.sqlite doctor --config sources.json
```

Check account access, receipts, checkpoint positions, pinned cases and journal entries before restarting sync. Schema 2 adds poll state and review tables. It leaves legacy evidence unchanged. Legacy poll completion and adapter labels become available on the next successful pass. Return legacy pending proposals for a new submission. No proposal snapshot is inferred retroactively.

For rollback before adopting new writes, use the old software on a private copy of the original backup. Preserve any post-upgrade records for reconciliation. Never downgrade schema 2 in place. Restoring into a fresh path verifies SQLite integrity and foreign keys, migrates the copy and invalidates restored sessions. Keep the original backup restricted because it still contains account hashes and session digests.

## Case decisions

Open a case from an exception to freeze its effective time, receipt cutoff and rule. Add notes or use Attach receipt with an operational receipt number. Attachments are separate from the opening evidence. The review snapshot captures the current related pools, suppliers and customers on submission. Reviewers can inspect that snapshot and compare it with the historical opening evidence. Changes to those winning observations or time eligibility block approval. A reviewer returns the proposal and the owner submits a revision. The approver must differ from the submitter.

Approval authorizes no upstream operation. Use Report external execution only when an operator confirms outside work. Report resolution records the disposition. Reopening preserves every prior decision. Keep sensitive account or payment details out of shared notes.

## Advanced training with separate processes

```sh
relaysill demo-init ./training
```

In a second terminal, start the demo distributor API with `relaysill demo-feed ./training`. In the first terminal, synchronize all three feeds and start the desk.

```sh
relaysill --db desk.sqlite sync training/sources.json
relaysill --db desk.sqlite serve
```

Open [the desk](http://127.0.0.1:8021). Select **Hazel Toolworks**, then **SO-4817**. The order starts short 30 units, assuming upstream dates and stock counts supplied by the training feeds. Open the order or supplier evidence to compare the normalized fields, original event, effective time, ingestion time and source position.

As the analyst, open an investigation and submit a proposed response. Sign in separately as the approver to review the pinned evidence, then approve or return the case with a note. The analyst records resolution after the handoff. Sign in as the administrator to inspect source counts, duplicate deliveries and recent quarantine. Stop both services with Ctrl-C when finished.

The scenario uses dates relative to demo creation. To reproduce the original view after time has passed, use **Replay a snapshot** and enter the creation time, or create a fresh training directory with a fixed `--base` and replay that effective time. A receipt cutoff also controls which late-arriving observations are visible.

## Routine operation

- Keep the source configuration and credentials accessible only to the service account. Run `sync path/to/sources.json --interval 30` as a separate local process or call the one-pass command with a supervisor. Each pass emits structured receipts and exits nonzero if any source failed. A pass that reaches its page budget reports `caught_up: false`.
- Review **Source health** after an upstream outage, contract change or backlog. An empty result is a successful poll. The last committed records remain usable while feeds are unavailable. Check the relevant upstream systems before approving a time-sensitive commitment.
- Keep files and database sources append-only. Repair malformed records upstream by appending a corrected event with a new event ID. See the [connector contract](connectors.md) for safe recovery after a source reset.
- Provision individual users via `user-add`. Use `user-disable NAME` to disable an account and revoke its sessions. An administrator can edit an abandoned case on behalf of the owner, while the history still records the administrator's identity. Create a new account to rotate credentials without deleting the old audit identity.
- Back up with `relaysill --db desk.sqlite backup ./desk-backup.sqlite`. The command refuses to overwrite an existing path. Store the database and source configuration separately under restricted permissions. Backups include operational evidence, password hashes and live session digests.
- Restore to an unused destination with `relaysill --db recovered.sqlite restore desk-backup.sqlite`. Check the recovered data before switching services.

The console binds to IPv4 loopback. Keep it off the public internet. See [Security](../SECURITY.md) for trust boundaries.
