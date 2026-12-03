import os
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'scripts'))
import vault_tools  # noqa: E402


class LocalTimeTest(unittest.TestCase):
    def test_now_follows_process_timezone(self):
        if not hasattr(time, 'tzset'):
            self.skipTest('tzset が無い環境')
        old = os.environ.get('TZ')
        try:
            for tz, hours in (('Asia/Tokyo', 9), ('America/Los_Angeles', None), ('UTC', 0)):
                os.environ['TZ'] = tz
                time.tzset()
                now = vault_tools.now_local()
                self.assertIsNotNone(now.utcoffset())
                if hours is not None:
                    self.assertEqual(now.utcoffset().total_seconds(), hours * 3600)
                else:
                    self.assertLess(now.utcoffset().total_seconds(), 0)
                self.assertEqual(vault_tools.today_local(), now.date())
        finally:
            if old is None:
                os.environ.pop('TZ', None)
            else:
                os.environ['TZ'] = old
            time.tzset()


if __name__ == '__main__':
    unittest.main()
