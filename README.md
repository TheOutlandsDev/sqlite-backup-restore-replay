# Seeded SQLite backup and restore replay

This local candidate takes a backup of a fictional ledger, restores it into a fresh directory, and checks the restored records. It runs on Linux with CPython 3.12.7 and SQLite 3.37 or later, using the Python standard library.

```sh
python3.12 -I -B replay.py
```

| Case | Archive checksum | SQLite integrity | Application result |
| --- | --- | --- | --- |
| Complete backup | Matches | OK | Three records totaling 42 |
| Damaged archive | Mismatch | Skipped | Rejected before creating the restore |
| Incomplete backup | Matches | OK | Two records totaling 24, so the expected state check fails |

The [frozen expectations](fixtures/replay.expected.json) give the exact records and outcomes. The command exits with status 1 if the observations differ. See the [methods](METHODS.md) for how each check is performed.

## Check service recovery

```sh
python3.12 -I -B replay.py --check-service
```

The optional check starts a small HTTP service on a temporary loopback port for each restored database that passes SQLite integrity checks. It checks readiness and the records served from that database.

| Case | Service startup | `GET /readyz` | `GET /entries` |
| --- | --- | --- | --- |
| Complete backup | Starts | `200` | `200` with all three expected records |
| Damaged archive | Skipped | Skipped | Skipped |
| Incomplete backup | Starts | `503` | `503` while expected records are missing |

The replay compares the HTTP responses with the frozen expectations and exits with status 1 on a mismatch. It shuts down the service and removes the temporary database after the checks.

## License

The original code, documentation, and fictional fixtures are available under the [Apache License, Version 2.0](LICENSE). See [NOTICE](NOTICE) for attribution.
