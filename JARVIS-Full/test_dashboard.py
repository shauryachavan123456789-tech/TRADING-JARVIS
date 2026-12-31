import tempfile
import unittest
from pathlib import Path
from dashboard import read_status


class TestStatus(unittest.TestCase):
    def test_channel(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            record = folder / "JarvisPublic_custom.csv"
            record.write_bytes(b"100,XAUUSD,2350.01,Watching\r\n")
            self.assertEqual(read_status(folder, "custom", 102),
                             ("XAUUSD", "2350.01", "Watching", 2))
            self.assertGreater(read_status(folder, "custom", 200)[3], 30)
            with self.assertRaises(ValueError):
                read_status(folder, "../custom", 102)
            for data in (b"", b"100,XAUUSD,nan,watch", b"x"*513, b"200,XAUUSD,1,watch"):
                record.write_bytes(data)
                with self.assertRaises(ValueError):
                    read_status(folder, "custom", 102)


if __name__ == "__main__":
    unittest.main()
