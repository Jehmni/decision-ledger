from contextlib import closing
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from decision_ledger import audit, connect, policy, record


class LedgerTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "test.db"
        self.db = connect(self.path)
        self.addCleanup(self.db.close)
        policy(self.db, "v1", 2000)

    def test_boundary(self):
        self.assertEqual(record(self.db, "A", 2000, "v1")["route"], "locker")
        self.assertEqual(record(self.db, "B", 2001, "v1")["route"], "counter")

    def test_cannot_redefine_version(self):
        policy(self.db, "v1", 2000)
        with self.assertRaises(ValueError):
            policy(self.db, "v1", 1500)
        self.assertEqual(record(self.db, "A", 1800, "v1")["route"], "locker")

    def test_dry_run_preserves_original(self):
        original = record(self.db, "A", 1750, "v1")
        policy(self.db, "v2", 1500)
        with closing(connect(self.path)) as other:
            report = audit(other, "v2")
            self.assertEqual(report["changes"], [dict(request_id="A", previous="locker",
                                                     proposed="counter")])
            self.assertEqual(record(other, "A", 1750, "v1"), original)
            self.assertFalse(audit(other)["mismatches"])

    def test_concurrent_retries(self):
        def retry(_):
            with closing(connect(self.path)) as db:
                return record(db, "same", 1750, "v1")
        with ThreadPoolExecutor(max_workers=4) as pool:
            outputs = list(pool.map(retry, range(12)))
        self.assertTrue(all(result == outputs[0] for result in outputs))
        self.assertEqual(audit(self.db)["checked"], 1)

    def test_unknown_policy(self):
        with self.assertRaises(ValueError):
            record(self.db, "A", 20, "missing")
        self.assertEqual(audit(self.db)["checked"], 0)

    def test_conflicting_retry(self):
        record(self.db, "A", 10, "v1")
        with self.assertRaises(ValueError):
            record(self.db, "A", 11, "v1")

    def test_detects_changed_limit_without_route_change(self):
        record(self.db, "A", 42, "v1")
        with self.db:
            self.db.execute("UPDATE policies SET max_grams=1999")
        self.assertEqual(audit(self.db)["mismatches"], ["A"])

    def test_malformed_weight(self):
        for grams in (0, -1, 1.5, True, 2**63):
            with self.subTest(grams=grams), self.assertRaises(ValueError):
                record(self.db, "A", grams, "v1")
