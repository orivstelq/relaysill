# Relaysill

Investigate supplier disruptions, order shortages and stock discrepancies from append-only observations. Follow a line through its shared inventory pool, compare a hypothetical receipt and submit an evidence-backed response for independent review. Relaysill reads source systems and records decisions locally. Operators perform external changes separately.

[Try Northline Spares](https://orivstelq.github.io/relaysill/demo/) · [Install](https://orivstelq.github.io/relaysill/install.html) · [Release files](https://github.com/orivstelq/relaysill/releases/latest)

![Synthetic order SO-4817 and its allocation](docs/images/desk.png)

## First investigation

Use Python 3.12 and uv on macOS or Ubuntu. Download the 1.0.0 wheel, source archive, runtime manifest, release verification record, SBOM and SHA256SUMS into an empty directory.

```sh
shasum -a 256 -c SHA256SUMS
uv venv --python 3.12
uv pip sync --require-hashes relaysill-runtime.txt
uv pip install --no-deps relaysill-1.0.0-py3-none-any.whl
.venv/bin/relaysill demo ./northline
```

Open the printed loopback address. Find the generated training accounts in `northline/local-accounts.json`. Sign in as analyst, select Hazel Toolworks and inspect SO-4817. Compare supply, open a case and request approval. Review as the separate approver. Ctrl-C stops both services. The directory remains private and cannot be reused for initialization.

From a checkout, run `uv sync --locked --python 3.12` and then `uv run --locked relaysill demo ../northline`. Keep training directories outside the checkout. A single-host desk supports 30,000 canonical entities per snapshot. It relies on complete source feeds, consistent units and verified identity mappings.

- [Operator guide and upgrade](docs/operator.md)
- [Connector contracts](docs/connectors.md)
- [Allocation, replay and scenarios](docs/architecture.md)
- [Security and limitations](SECURITY.md)
- [Northline implementation exercise](docs/engagement.md)
- [Workflow assessment](docs/gap-assessment.md)
- [Qualification](docs/qualification.md) and [verification](docs/verification.md)
