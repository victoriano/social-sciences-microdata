import importlib.util
import sys
import unittest
from pathlib import Path

import pyarrow as pa

directory = Path(__file__).parents[1] / 'Global/pisa/pipelines'
sys.path.insert(0, str(directory))
spec = importlib.util.spec_from_file_location('export_graphext_basic', directory / 'export_graphext_basic.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class BasicGraphextTests(unittest.TestCase):
    def test_pack_distinguishes_no_from_missing(self):
        table = pa.table({'a': [1., 2., None], 'b': [2., None, 1.]})
        packed = module.pack_block(table, {'a': 'Internet', 'b': 'Ordenador'}, {1: 'Sí', 2: 'No'}).to_pylist()
        self.assertEqual(packed, ['[Internet: Sí|Ordenador: No]', '[Internet: No|Ordenador: Sin dato]', '[Internet: Sin dato|Ordenador: Sí]'])

    def test_unknown_codes_fail_instead_of_becoming_absence(self):
        with self.assertRaises(ValueError):
            module.pack_block(pa.table({'a': [97.]}), {'a': 'Internet'}, {1: 'Sí', 2: 'No'})

    def test_blocks_do_not_duplicate_original_items(self):
        items = [n for _, columns, _ in module.BLOCKS.values() for n in columns]
        self.assertEqual(len(items), 15)
        self.assertEqual(len(set(items)), 15)
        self.assertFalse(set(items) & set(module.KEEP))
