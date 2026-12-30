import tempfile
import unittest
from pathlib import Path

from src.extract import read_csv


class TestReadCsv(unittest.TestCase):

    def test_excel_byte_order_mark_is_not_part_of_the_first_column(self):
        for encoding in ("utf-8", "utf-8-sig"):
            with self.subTest(encoding=encoding):
                with tempfile.TemporaryDirectory() as folder:
                    path = Path(folder) / "orders.csv"
                    path.write_text(
                        "order_id,city\nORD001,Jyväskylä\n", encoding=encoding
                    )

                    self.assertEqual(
                        read_csv(path),
                        [{"order_id": "ORD001", "city": "Jyväskylä"}],
                    )


if __name__ == "__main__":
    unittest.main()
