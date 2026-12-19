import importlib.util
import json
import re
import tempfile
import unittest
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

spec = importlib.util.spec_from_file_location('export_graphext', Path(__file__).parents[1] / 'Global/pisa/pipelines/export_graphext.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def test_export_roundtrip_and_recipe(tmp_path):
    source = tmp_path / 'input.parquet'
    original = pa.table({'pisa_year': [2022, 2025], 'sexo': pa.array(['Varón', None], type=pa.large_string()),
                         'HISCED': [3., 3.], 'PV1MATH': [410., 430.], 'empty': pa.array([None, None], type=pa.float64())})
    pq.write_table(original, source)
    for year in (2022, 2025):
        (tmp_path / f'spain_{year}_metadata.json').write_text(json.dumps({
            'labels': {'HISCED': 'Highest education'},
            'value_labels': {'HISCED': {'3': str(year)}}}))
    out = tmp_path / 'out'
    result = module.export(source, out)
    actual = pq.read_table(out / 'pisa_espana_2022_2025_graphext.parquet')
    assert actual.select(original.column_names).equals(module.standard_strings(original))
    assert result['types']['string'] == 1
    assert result['groups']['Cobertura · Sin valores observados'] == 1
    assert result['groups']['Cobertura · Solo 2022'] == 1
    text = (out / 'graphext_config.txt').read_text()
    assert 'diccionarios de valores difieren' in text
    metadata_calls = [line for line in text.splitlines() if line.startswith('configure_column_metadata')]
    assert len(metadata_calls) == len(original.column_names)
    for line in metadata_calls:
        match = re.fullmatch(r'configure_column_metadata\(ds\.(\w+), (.*)\)', line)
        assert match[1] in original.column_names
        assert set(json.loads(match[2])) == {'label', 'description'}
    assert 'create_project' not in text
    assert (out / 'graphext_receta_completa.txt').read_text().count('create_project(ds)') == 1


def test_groups_separate_targets_and_weights():
    assert module.group_for('PV10READ', '').startswith('02')
    assert module.group_for('W_FSTURWT1', '').startswith('90')
    assert module.group_for('ESCS', '').startswith('04')


class GraphextExportTests(unittest.TestCase):
    def test_roundtrip(self):
        with tempfile.TemporaryDirectory() as directory:
            test_export_roundtrip_and_recipe(Path(directory))

    def test_groups(self):
        test_groups_separate_targets_and_weights()
