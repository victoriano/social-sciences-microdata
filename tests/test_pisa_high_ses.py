import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd
from statsmodels.regression.linear_model import WLS

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'Global/pisa/analysis'))
import high_ses_hypotheses as h


class HighSesStatisticsTests(unittest.TestCase):
    def setUp(self):
        self.rng = np.random.default_rng(88341)

    def test_all_weighted_regressions_match_independent_statsmodels(self):
        x = np.column_stack([np.ones(100), self.rng.normal(size=(100, 3))])
        y = self.rng.normal(size=(100, 2))
        w = self.rng.uniform(.1, 3, size=(100, 4))
        result = h.wls_draws(x, y, w)
        for r in range(4):
            for pv in range(2):
                expected = WLS(y[:, pv], x, weights=w[:, r]).fit().params
                np.testing.assert_allclose(result[r, :, pv], expected, atol=1e-12)

    def test_within_school_matches_explicit_school_dummies(self):
        schools = np.repeat(np.arange(10), 15)
        x = self.rng.normal(size=(150, 3))
        y = self.rng.normal(size=(150, 2)) + schools[:, None]
        w = self.rng.uniform(.1, 3, size=(150, 4))
        w[schools == 0, 2] = 0  # A BRR replicate may give a school zero weight.
        result = h.wls_draws(x, y, w, schools)
        expanded = np.column_stack([x, pd.get_dummies(schools, dtype=float)])
        for r in range(4):
            for pv in range(2):
                expected = WLS(y[:, pv], expanded, weights=w[:, r]).fit().params[:3]
                np.testing.assert_allclose(result[r, :, pv], expected, atol=1e-11)

    def test_rank_deficiency_fails_instead_of_silent_regularization(self):
        with self.assertRaises(ValueError):
            h.wls_draws(np.ones((10, 2)), np.ones((10, 1)), np.ones((10, 81)))

    def test_quartiles_keep_missing_separate_and_ties_together(self):
        x = pd.Series([1., 1., 2., 3., 4., np.nan])
        q, cuts = h.quartiles(x, pd.Series([1.] * 6))
        self.assertEqual(q.iloc[0], q.iloc[1])
        self.assertEqual(q.iloc[-1], 'Sin dato')
        self.assertEqual(len(cuts), 3)

    def test_paired_replicates_preserve_covariance(self):
        a = self.rng.normal(size=(81, 10))
        result = h.interval((a + 7) - a)
        self.assertAlmostEqual(result['estimate'], 7)
        self.assertLess(result['se'], 1e-12)

    def test_screen_thresholds_match_questionnaire_boundaries(self):
        self.assertEqual(h.BEHAVIORS['ST326Q05JA'][3](pd.Series([4, 5])).tolist(), [False, True])
        self.assertEqual(h.BEHAVIORS['IC177Q05JA'][3](pd.Series([3, 4])).tolist(), [False, True])

    def test_fdr_does_not_improve_nominal_p_values(self):
        f = h.add_bh(pd.DataFrame({'p': [.0001, .01, .04, .2]}))
        self.assertTrue((f.q_bh >= f.p).all())


if __name__ == '__main__':
    unittest.main()
