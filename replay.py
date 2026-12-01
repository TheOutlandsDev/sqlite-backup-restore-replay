"""Build fictional SQLite backups and verify their exact restored state."""

from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory


FIXTURES = Path(__file__).resolve().parent / "fixtures"


def make_backup(directory, records):
    directory.mkdir()
    source = directory / "source.sqlite3"
    backup = directory / "backup.sqlite3"
    with closing(sqlite3.connect(source)) as database:
        with database:
            database.execute("""
                CREATE TABLE ledger_entries (
                    id TEXT PRIMARY KEY NOT NULL,
                    amount INTEGER NOT NULL CHECK (amount >= 0)
                ) STRICT
            """)
            database.executemany(
                "INSERT INTO ledger_entries (id, amount) VALUES (:id, :amount)", records
            )
        with closing(sqlite3.connect(backup)) as destination:
            database.backup(destination)
    return backup, sha256(backup.read_bytes()).hexdigest()


def verify_restore(archive, expected_checksum, restore_directory, expected_records):
    restored = restore_directory / "ledger.sqlite3"
    backup_bytes = archive.read_bytes()
    if sha256(backup_bytes).hexdigest() != expected_checksum:
        return {
            "checksum": "mismatch",
            "restore_created": restored.exists(),
            "sqlite_integrity": "not_run",
            "application": None,
            "outcome": "checksum_rejected",
        }

    restore_directory.mkdir()
    with restored.open("xb") as handle:
        handle.write(backup_bytes)

    result = {
        "checksum": "match",
        "restore_created": restored.is_file(),
        "sqlite_integrity": "failed",
        "application": None,
        "outcome": "sqlite_integrity_failed",
    }
    try:
        with closing(sqlite3.connect(restored.as_uri() + "?mode=ro", uri=True)) as database:
            if database.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                return result
            result["sqlite_integrity"] = "ok"
            rows = database.execute("SELECT id, amount FROM ledger_entries ORDER BY id").fetchall()
            record_count, total = database.execute(
                "SELECT COUNT(*), COALESCE(SUM(amount), 0) FROM ledger_entries"
            ).fetchone()
    except sqlite3.DatabaseError:
        if result["sqlite_integrity"] == "ok":
            result["outcome"] = "application_unreadable"
        return result

    expected_rows = sorted((row["id"], row["amount"]) for row in expected_records)
    matches = rows == expected_rows
    result["application"] = {
        "record_count": record_count,
        "total": total,
        "record_set_matches": matches,
    }
    result["outcome"] = "verified" if matches else "application_state_mismatch"
    return result


def replay(seed, expected_records):
    if seed["synthetic_fixture"] is not True or seed["schema_version"] != 1:
        raise ValueError("Expected the authored fictional SQLite fixture")
    with TemporaryDirectory(prefix="sqlite-restore-replay-") as temporary:
        root = Path(temporary)
        archive, checksum = make_backup(root / "valid-source", seed["records"])
        valid = verify_restore(archive, checksum, root / "valid-restore", expected_records)

        damaged_bytes = bytearray(archive.read_bytes())
        damaged_bytes[-1] ^= 1
        damaged_archive = root / "damaged.sqlite3"
        with damaged_archive.open("xb") as handle:
            handle.write(damaged_bytes)
        damaged = verify_restore(
            damaged_archive, checksum, root / "damaged-restore", expected_records
        )

        partial_rows = [
            row for row in seed["records"] if row["id"] != seed["omit_in_incomplete_backup"]
        ]
        partial_archive, partial_checksum = make_backup(root / "partial-source", partial_rows)
        incomplete = verify_restore(
            partial_archive, partial_checksum, root / "partial-restore", expected_records
        )

    return {
        "schema_version": 1,
        "fixture_id": seed["fixture_id"],
        "synthetic_fixture": True,
        "valid": valid,
        "damaged": damaged,
        "incomplete": incomplete,
    }


def main():
    seed = json.loads((FIXTURES / "seed.json").read_text(encoding="utf-8"))
    expected = json.loads((FIXTURES / "replay.expected.json").read_text(encoding="utf-8"))
    result = replay(seed, expected["expected_records"])
    print(json.dumps(result, indent=2))
    if result != expected["result"]:
        print("Replay differs from the frozen expected result.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
