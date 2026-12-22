import unittest
from datetime import datetime
from unittest.mock import MagicMock, patch

import oracle_interval


class IntervalTests(unittest.TestCase):
    def test_input_before_connection(self):
        connect = MagicMock()
        for seconds, ids in [(0, []), (61, []), (5, ["invalid'"]), (5, ["a"*11 + str(i) for i in range(10, 41)])]:
            with self.assertRaises(ValueError):
                oracle_interval.sample(connect, "test", seconds, ids)
        connect.assert_not_called()

    def test_sample(self):
        key = "a" * 13
        missing = "b" * 13
        connection = MagicMock()
        cursor = connection.__enter__.return_value.cursor.return_value.__enter__.return_value
        now = datetime.now()
        cursor.fetchone.side_effect = [('db', now, now), (3, 1), ('db', now, now), (1, 0)]
        cursor.__iter__.side_effect = [
            iter([('DB time', 20), ('DB CPU', 5)]),
            iter([('log file sync', 1, 2, 1, 2), ('log file parallel write', 0, 0, 2, 2),
                  ('reset', 3, 3, 3, 3)]),
            iter([(0, key, 1, 1, 1, 1, 1, 1, 1), (0, missing, 1, 1, 1, 1, 1, 1, 1)]),
            iter([('DB time', 2000020), ('DB CPU', 500005)]),
            iter([('log file sync', 3, 4002, 3, 4002), ('log file parallel write', 0, 0, 3, 5002),
                  ('reset', 1, 1, 1, 1)]),
            iter([(0, key, 1, 3, 51, 31, 101, 1, 2), (0, missing, 2, 3, 3, 3, 3, 3, 3)]),
        ]
        with patch.object(oracle_interval, 'time') as clock:
            clock.monotonic.side_effect = [1, 5]
            data = oracle_interval.sample(lambda name: connection, "test", 4, [key, missing])
        self.assertEqual(data['average_active_sessions'], 0.5)
        self.assertEqual(data['foreground_waits'][0]['avg_ms'], 2)
        self.assertEqual(data['log_file_parallel_write_all']['avg_ms'], 5)
        self.assertEqual(data['skipped_events'], 1)
        self.assertEqual(data['sql'][0]['gets_per_exec'], 50)
        self.assertEqual(data['unavailable_sql_ids'], [missing])
        self.assertNotIn(key, cursor.execute.call_args.args[0])
        connection.__exit__.assert_called_once()

    def test_restart(self):
        with self.assertRaises(ValueError):
            oracle_interval.summarize(dict(instance='a', startup=1), dict(instance='a', startup=2), [])
