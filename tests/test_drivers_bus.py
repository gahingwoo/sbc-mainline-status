import tempfile
import unittest
from pathlib import Path

from sbcml.drivers import bus_name_match, child_walk_match, index_drivers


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


class ChildWalk(unittest.TestCase):
    def index(self, body):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "drivers/net/dpaa2-mac.c"
            f.parent.mkdir(parents=True)
            f.write_text(body)
            return index_drivers(Path(d))

    def test_children_of_a_node_found_by_name_and_walked(self):
        full = self.index('static void *get(void)\n{\n\tdpmacs = of_find_node_by_name(NULL, "dpmacs");\n'
                          '\tparent = of_fwnode_handle(dpmacs);\n\tfwnode_for_each_child_node(parent, child) {\n'
                          '\t}\n\treturn NULL;\n}\n')
        self.assertEqual(child_walk_match("/soc/fsl-mc@80c000000/dpmacs/ethernet@1", full),
                         ["drivers/net/dpaa2-mac.c"])
        self.assertIsNone(child_walk_match("/soc/fsl-mc@80c000000/dpmacs", full))  # the node itself
        self.assertIsNone(child_walk_match("/soc/other/ethernet@1", full))

    def test_lookup_without_walk_takes_no_children(self):
        full = self.index('static void *get(void)\n{\n\tnp = of_find_node_by_name(NULL, "cpu");\n'
                          '\treturn np;\n}\n\nstatic void other(void)\n{\n'
                          '\tfor_each_child_of_node(x, child) {\n\t}\n}\n')
        self.assertIsNone(child_walk_match("/cpus/cpu/x", full))
