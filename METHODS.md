# SQLite backup and restore replay methods

The [seed](fixtures/seed.json) creates three fictional ledger entries with amounts 11, 13, and 18. The separate [expected result](fixtures/replay.expected.json) records the exact rows and expected result of every case. These are checked against a new temporary database on each run.

The replay commits the seed rows and uses SQLite's backup API to create a separate snapshot. It records a SHA-256 digest over the snapshot bytes. The restore checks those bytes first and writes a new file only after they match. A read-only SQLite connection runs `PRAGMA integrity_check` and the ledger queries. The application check compares sorted record identities and amounts with the expected rows, then reports the count and total.

The damaged case flips one byte and presents the original digest. The incomplete case builds a legitimate new SQLite backup with one record omitted and records its correct digest. It exercises the application check after both integrity checks pass. The replay uses disposable local paths and outputs only aggregate results for the three fictional cases. Its scope is the seeded ledger and the SQLite backup method. [Blueprint recovery guide](https://github.com/TheOutlandsDev/outlands-private-workspace-blueprint/blob/main/docs/05-operations.md#back-up-state-then-prove-recovery)
