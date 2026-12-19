import importlib.util
from pathlib import Path
import unittest
import pyarrow as pa

spec = importlib.util.spec_from_file_location('extended', Path(__file__).parents[1] / 'Global/pisa/pipelines/export_graphext_extended.py')
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


class ExtendedTests(unittest.TestCase):
    def test_selection_and_no_duplicates(self):
        codes = [n for fields in m.GROUPS.values() for n in fields]
        self.assertEqual(len(codes), 45)
        self.assertEqual(len(set(codes)), 45)
        self.assertEqual(len(m.GROUPS['07 · Inteligencia artificial']), 9)

    def test_missing_never_unavailable_distinct(self):
        values = m.decode(pa.array([None, 1., 6.]), m.CATEGORIES['IC170Q10DA']).to_pylist()
        self.assertEqual(values, [None, 'Nunca o casi nunca', 'No disponible en el centro'])

    def test_unexpected_category_fails(self):
        with self.assertRaises(ValueError):
            m.decode(pa.array([99.]), m.FREQUENCY)
