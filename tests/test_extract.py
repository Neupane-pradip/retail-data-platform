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

    def test_unclosed_quote_stops_the_read_and_names_the_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "customers.csv"
            path.write_text(
                'customer_id,city\nCUST001,"Tampere\nCUST002,Oulu\n',
                encoding="utf-8",
            )

            with self.assertRaisesRegex(ValueError, "customers.csv"):
                read_csv(path)

    def test_missing_columns_are_named(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "orders.csv"

            for text in ("id,city\nORD001,Oulu\n", ""):
                with self.subTest(text=text):
                    path.write_text(text, encoding="utf-8")

                    with self.assertRaisesRegex(
                        ValueError, "orders.csv is missing columns: order_id"
                    ):
                        read_csv(path, ("order_id", "city"))


if __name__ == "__main__":
    unittest.main()
