import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path
import pandas as pd

directory = Path(__file__).parents[1]/'Global/pisa/pipelines'
sys.path.insert(0,str(directory))
from extract_historical_spain import layout, fixed
from export_graphext_history import weighted_quartile


class HistoryTests(unittest.TestCase):
    def test_fixed_width_country_missing_ranges_and_trailing_padding(self):
        with tempfile.TemporaryDirectory() as temp:
            p=Path(temp)
            controls=['DATA LIST /','CNT 1 - 3 (A)']
            controls += [f'V{i} {4+i*2} - {5+i*2}' for i in range(51)]
            controls += ['.','VARIABLE LABELS','V0 "Example"','.','MISSING VALUES V0 TO V2 (99).']
            (p/'control').write_text('\n'.join(controls))
            row='ESP'+'99'*3+'01'*48
            (p/'data').write_text(row+'\n'+'FRA'+'01'*51+'\n')
            f,m=fixed(p/'data',p/'control')
            self.assertEqual(len(f),1)
            self.assertTrue(f[['V0','V1','V2']].isna().all().all())
            self.assertEqual(f.V3.iloc[0],1)
            self.assertEqual(m['labels']['V0'],'Example')

    def test_weighted_quartiles_preserve_missing(self):
        q=weighted_quartile(pd.Series([-2.,-1.,1.,2.,None]),pd.Series([1.,1.,1.,1.,1.]))
        self.assertTrue(pd.isna(q.iloc[-1]))
        self.assertTrue(set(q.dropna()) <= {'Q1','Q2','Q3','Q4'})
