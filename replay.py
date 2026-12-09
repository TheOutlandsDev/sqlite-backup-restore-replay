"""Build fictional SQLite backups and verify their exact restored state."""

from argparse import ArgumentParser
from contextlib import closing
from hashlib import sha256
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
from threading import Thread


FIXTURES = Path(__file__).resolve().parent / "fixtures"
RESTORED_NAME = "ledger.sqlite3"


def read_ledger(database):
    return database.execute("SELECT id, amount FROM ledger_entries ORDER BY id").fetchall()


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
    restored = restore_directory / RESTORED_NAME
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
            rows = read_ledger(database)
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


def probe_restored_service(restored, expected_rows):
    class LedgerHandler(BaseHTTPRequestHandler):
        timeout = 5

        def do_GET(self):
            if self.path not in ("/readyz", "/entries"):
                self.send_error(404)
                return

            try:
                with closing(sqlite3.connect(restored.as_uri() + "?mode=ro", uri=True)) as database:
                    rows = read_ledger(database)
            except sqlite3.DatabaseError:
                rows = None

            ready = rows == expected_rows
            if self.path == "/readyz":
                payload = {"ready": ready}
            elif ready:
                payload = {"records": [{"id": entry, "amount": amount} for entry, amount in rows]}
            else:
                payload = {"error": "ledger_not_ready"}

            body = json.dumps(payload).encode("utf-8")
            self.send_response(200 if ready else 503)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format, *args):
            pass

    with HTTPServer(("127.0.0.1", 0), LedgerHandler) as server:
        worker = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05})
        worker.start()
        try:
            evidence = {"started": True}
            with closing(HTTPConnection(*server.server_address, timeout=5)) as client:
                for label, path in (("readiness", "/readyz"), ("entries", "/entries")):
                    client.request("GET", path)
                    with client.getresponse() as response:
                        evidence[label] = {"status": response.status, "body": json.load(response)}
            return evidence
        finally:
            server.shutdown()
            worker.join()


def replay(seed, expected_records, *, check_service=False):
    if seed["synthetic_fixture"] is not True or seed["schema_version"] != 1:
        raise ValueError("Expected the authored fictional SQLite fixture")
    with TemporaryDirectory(prefix="sqlite-restore-replay-") as temporary:
        root = Path(temporary)
        archive, checksum = make_backup(root / "valid-source", seed["records"])

        damaged_bytes = bytearray(archive.read_bytes())
        damaged_bytes[-1] ^= 1
        damaged_archive = root / "damaged.sqlite3"
        with damaged_archive.open("xb") as handle:
            handle.write(damaged_bytes)
        partial_rows = [
            row for row in seed["records"] if row["id"] != seed["omit_in_incomplete_backup"]
        ]
        partial_archive, partial_checksum = make_backup(root / "partial-source", partial_rows)
        result = {
            "schema_version": 1,
            "fixture_id": seed["fixture_id"],
            "synthetic_fixture": True,
        }
        service_checks = {}
        expected_rows = sorted((row["id"], row["amount"]) for row in expected_records)
        for case, backup, digest in (
            ("valid", archive, checksum),
            ("damaged", damaged_archive, checksum),
            ("incomplete", partial_archive, partial_checksum),
        ):
            restore_directory = root / f"{case}-restore"
            recovery = verify_restore(backup, digest, restore_directory, expected_records)
            result[case] = recovery
            if check_service:
                if recovery["sqlite_integrity"] == "ok":
                    service_checks[case] = probe_restored_service(
                        restore_directory / RESTORED_NAME, expected_rows
                    )
                else:
                    service_checks[case] = {"started": False, "readiness": None, "entries": None}
        if check_service:
            result["service_checks"] = service_checks
        return result


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--check-service", action="store_true", help="check recovery over loopback HTTP")
    args = parser.parse_args()
    seed = json.loads((FIXTURES / "seed.json").read_text(encoding="utf-8"))
    expected = json.loads((FIXTURES / "replay.expected.json").read_text(encoding="utf-8"))
    result = replay(seed, expected["expected_records"], check_service=args.check_service)
    expected_result = expected["result"]
    if args.check_service:
        expected_result = {**expected_result, "service_checks": expected["service_checks"]}
    print(json.dumps(result, indent=2))
    if result != expected_result:
        print("Replay differs from the frozen expected result.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
