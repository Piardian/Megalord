# Local Parquet audit runner

This workflow runs on a Windows self-hosted GitHub Actions runner installed on the
machine that holds the local Parquet archive.

## Safety
- Read-only against the source audit directory.
- Reads Parquet metadata/schema and computes SHA-256 hashes.
- Writes reports only inside the checked-out repository workspace.
- Does not connect to MT5/broker APIs, replay strategies, or place orders.
- Manual-only workflow (workflow_dispatch).

## Required local path
Default: C:\Users\piard\Desktop\MegalordProject\audit

## Install the runner
1. Open repository Settings -> Actions -> Runners.
2. Choose New self-hosted runner -> Windows -> x64.
3. Follow GitHub's displayed commands on the computer containing the data.
4. Keep the runner online with labels self-hosted, Windows, X64.
5. Never paste the one-time registration token into chat or commit it.

## Run
Open Actions -> Local Parquet Data Audit -> Run workflow.
The workflow uploads parquet_metadata_audit.json and .md as an artifact.

The first pass inventories metadata only. Row-level validation is a separate phase.
