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

## License

The original code, documentation, and fictional fixtures are available under the [Apache License, Version 2.0](LICENSE). See [NOTICE](NOTICE) for attribution.
