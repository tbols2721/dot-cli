import unittest
from strict_output import strict_json

class StrictOutputTest(unittest.TestCase):
    def test_exact(self):
        self.assertEqual(strict_json(b'{"schema":1,"accepted":true}'),{"schema":1,"accepted":True})
    def test_duplicate_and_wrong_types(self):
        for raw in (b'{"schema":1,"schema":1}',b'{"schema":true}',b'{"accepted":1}',
                    b'{"local_manual":0}',b'{"schema":NaN}',b'[]'):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                strict_json(raw)

if __name__ == "__main__":
    unittest.main()
