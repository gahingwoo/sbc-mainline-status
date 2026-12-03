import tempfile
import unittest
from pathlib import Path

from sbcml.drivers import bus_name_match, index_drivers


class BusIdTables(unittest.TestCase):
    def test_i2c_id_table_binds_by_name(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "drivers/rtc/rtc-rx8025.c"
            f.parent.mkdir(parents=True)
            f.write_text('static const struct i2c_device_id rx8025_id[] = {\n'
                         '\t{ .name = "rx8025", .driver_data = 0 },\n\t{ "rx8035", 1 },\n\t{ }\n};\n')
            full = index_drivers(Path(d))
        self.assertEqual(bus_name_match("epson,rx8035", full, "i2c"), ["drivers/rtc/rtc-rx8025.c"])
        self.assertIsNone(bus_name_match("epson,rx8035", full, "spi"))  # another bus's table
        self.assertIsNone(bus_name_match("rx8035", full, "i2c"))  # no vendor prefix to drop
