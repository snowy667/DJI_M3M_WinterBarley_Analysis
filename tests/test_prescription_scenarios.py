"""Independent invariants for prescription units, interpolation and budgets."""
from pathlib import Path
import sys
import unittest
import numpy as np
import pandas as pd

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from m3m.prescription import PrescriptionParameters, baseline_budget, neighbor_matrix, calculate_prescription


class PrescriptionScenarios(unittest.TestCase):
    def grid(self):
        return pd.DataFrame(dict(region_id=[1,2,3,4], grid_row=[0,0,1,3], grid_col=[0,1,1,1],
            eligible=[True,True,False,False], valid_area_m2=[320.,400.,30.,1.],
            field_area_m2=[400.,400.,200.,20.], ndre_median=[.2,.4,.01,.99]))

    def test_area_weighted_neighbors_not_color_average(self):
        g=self.grid();s,W,a=neighbor_matrix(g)
        self.assertTrue(np.allclose(W[2],[320/720,400/720]))
        self.assertEqual(a[a.target_id==4].search_radius_cells.iloc[0],3)
        self.assertTrue(set(a.source_id)=={1,2})

    def test_physical_area_controls_amount_not_image_area(self):
        g=self.grid();p=PrescriptionParameters(100,response_k=0)
        result,_=calculate_prescription(g,p)
        self.assertTrue(np.allclose(result.amount_kg_n,[4,4,2,.2]))

    def test_equal_budget_includes_interpolated_areas_and_cap(self):
        g=self.grid();p=PrescriptionParameters(70,response_k=10,maximum_adjustment=.15)
        result,summary=calculate_prescription(g,p)
        self.assertLessEqual(abs(summary['total_n_kg']-7.14),p.balance_tolerance_kg_n)
        self.assertLessEqual(abs(result.adjustment_delta).max(),.15+1e-12)
        self.assertLess(result.rate_kg_n_ha.iloc[1],result.rate_kg_n_ha.iloc[0])

    def test_gray_ndre_is_never_reused(self):
        g=self.grid();p=PrescriptionParameters(70)
        a,_=calculate_prescription(g,p)
        g.loc[~g.eligible,'ndre_median']=[1000.,-1000.]
        b,_=calculate_prescription(g,p)
        self.assertTrue(np.allclose(a.rate_kg_n_ha,b.rate_kg_n_ha))

    def test_fertilizer_product_and_price_units(self):
        g=self.grid();p=PrescriptionParameters(100,response_k=0,product_n_fraction=.5,product_price_eur_kg=2)
        _,s=calculate_prescription(g,p)
        self.assertAlmostEqual(s['total_n_kg'],10.2)
        self.assertAlmostEqual(s['product_amount_kg'],20.4)
        self.assertAlmostEqual(s['material_cost_eur'],40.8)

    def test_zero_rate_and_zero_cap(self):
        for n0 in [0,70]:
            out,_=calculate_prescription(self.grid(),PrescriptionParameters(n0,maximum_adjustment=0))
            self.assertTrue(np.allclose(out.rate_kg_n_ha,n0))

    def test_budget_unknown_requires_explicit_input(self):
        self.assertEqual(baseline_budget(180,0,50,0,60),70)
        self.assertEqual(baseline_budget(180,0,50,0,200),0)
        with self.assertRaises(ValueError):baseline_budget(180,0,50,None,60)

    def test_balance_audit_reports_tolerance_and_real_residual(self):
        trace=[]
        p=PrescriptionParameters(70,response_k=10,maximum_adjustment=.15,balance_tolerance_kg_n=1e-10)
        _,s=calculate_prescription(self.grid(),p,balance_trace=trace)
        self.assertTrue(s['balance_converged'])
        self.assertLessEqual(abs(s['n_difference_kg']),p.balance_tolerance_kg_n)
        self.assertLessEqual(s['balance_initial_lower_residual_kg_n'],0)
        self.assertGreaterEqual(s['balance_initial_upper_residual_kg_n'],0)
        self.assertEqual(len(trace),s['balance_iterations'])
        self.assertLessEqual(abs(trace[-1]['residual_kg_n']),p.balance_tolerance_kg_n)

    def test_balance_fails_explicitly_if_iteration_limit_is_too_small(self):
        p=PrescriptionParameters(70,response_k=10,maximum_adjustment=.15,balance_max_iterations=1)
        with self.assertRaisesRegex(RuntimeError,'did not converge'):
            calculate_prescription(self.grid(),p)

    def test_reject_invalid_parameters_and_missing_sources(self):
        with self.assertRaises(ValueError):PrescriptionParameters(70,maximum_adjustment=1).validate()
        with self.assertRaises(ValueError):PrescriptionParameters(70,product_n_fraction=0).validate()
        g=self.grid();g['eligible']=False
        with self.assertRaises(ValueError):neighbor_matrix(g)


if __name__=='__main__':unittest.main()
