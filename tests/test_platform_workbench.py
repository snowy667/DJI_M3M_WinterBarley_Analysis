"""Platform integration checks for unknown inputs, live reruns and exports."""
from dataclasses import replace
from io import BytesIO
from pathlib import Path
import json
import sys
import unittest
import zipfile

import numpy as np
import pandas as pd

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"src"))
from m3m.platform import BudgetInputs, export_files, load_catalog, load_dataset, project_path, run_scenario
from m3m.prescription import PrescriptionParameters


class PlatformData(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.meta=load_catalog()[0]
        cls.grid,cls.prepared,cls.config,cls.fingerprint=load_dataset(cls.meta)

    def calculate(self,parameters=PrescriptionParameters(70),mode="demo",baseline="budget"):
        return run_scenario(self.grid,self.prepared,self.meta,parameters,input_mode=mode,budget_mode=baseline,
                            budget_inputs=BudgetInputs(180,0,50,0,60,7) if baseline=="budget" else None,
                            data_fingerprint=self.fingerprint)

    def test_golden_default_result_and_scope(self):
        result=self.calculate();s=result["summary"]
        self.assertEqual(len(result["grid"]),331)
        self.assertEqual(int(result["grid"].eligible.sum()),243)
        self.assertAlmostEqual(s["total_n_kg"],753.8445002279424,places=7)
        self.assertAlmostEqual(s["minimum_rate"],61.273419991,places=7)
        self.assertAlmostEqual(s["maximum_rate"],79.803269883,places=7)
        self.assertLessEqual(abs(s["n_difference_kg"]),1e-8)
        self.assertEqual(self.meta["available_seasons"],["春季"])

    def test_unknown_is_not_zero_and_direct_mode_drops_budget(self):
        with self.assertRaisesRegex(ValueError,"航飞前已施氮量"):
            BudgetInputs(180,0,50,0,None).resolve()
        result=self.calculate(PrescriptionParameters(90),"custom","direct")
        self.assertIsNone(result["manifest"]["budget_inputs"])
        self.assertFalse(result["manifest"]["observed_farm_records_verified"])
        with self.assertRaises(ValueError):project_path("../outside.json")

    def test_exports_share_calculation_and_source_weights(self):
        result=self.calculate();files=export_files(result,self.prepared)
        with zipfile.ZipFile(BytesIO(files["prescription_bundle.zip"])) as archive:
            table=pd.read_csv(BytesIO(archive.read("prescription.csv")))
            geo=json.loads(archive.read("prescription.geojson"))
            manifest=json.loads(archive.read("scenario.json"))
            audit=pd.read_csv(BytesIO(archive.read("neighbor_weights.csv")))
        self.assertEqual(len(geo["features"]),len(table))
        self.assertAlmostEqual(table.amount_kg_n.sum(),manifest["summary"]["total_n_kg"],places=9)
        self.assertTrue(np.allclose(table.product_rate_kg_ha*.46,table.rate_kg_n_ha))
        self.assertEqual(audit.target_id.nunique(),88)
        self.assertTrue(np.allclose(audit.groupby("target_id").weight.sum(),1))
        self.assertEqual(manifest["grid_sha256"],self.fingerprint)


class PlatformUI(unittest.TestCase):
    def app(self):
        from streamlit.testing.v1 import AppTest
        app=AppTest.from_file(str(ROOT/"app/streamlit_app.py"),default_timeout=30).run()
        return app.radio(key='workspace_page').set_value('变量施氮').run()

    def assert_clean(self,at):
        self.assertEqual(len(at.exception),0,[x.message for x in at.exception])

    def submit(self,at):
        at.button(key="generate_prescription").click().run()
        self.assert_clean(at)

    def test_initial_display_and_parameter_rerun(self):
        at=self.app();self.assert_clean(at)
        self.assertEqual(at.metric[0].value,"753.84")
        at.slider(key="demo_cap").set_value(10)
        self.submit(at)
        result=at.session_state["result"]
        self.assertAlmostEqual(result["summary"]["maximum_rate"],77,places=7)
        self.assertLessEqual(abs(result["summary"]["n_difference_kg"]),1e-8)
        at.selectbox(key="demo_mode").set_value("直接比例")
        self.submit(at)
        self.assertGreater(at.session_state["result"]["summary"]["n_difference_kg"],0)

    def test_custom_missing_clears_result_then_explicit_zero_recovers(self):
        at=self.app()
        at.radio(key="input_source").set_value("自定义输入").run()
        self.assertIsNone(at.number_input(key="custom_prior").value)
        self.assertIsNone(at.number_input(key="custom_other").value)
        self.assertIsNone(at.session_state["result"])
        self.submit(at)
        self.assertTrue(any("Please enter" in e.value for e in at.error))
        at.number_input(key="custom_yadj").set_value(0.)
        at.number_input(key="custom_prior").set_value(60.)
        at.number_input(key="custom_other").set_value(0.)
        self.submit(at)
        self.assertEqual(at.session_state["result"]["manifest"]["input_mode"],"custom")
        self.assertAlmostEqual(at.session_state["result"]["summary"]["n0_kg_n_ha"],70)

    def test_zero_direct_budget_and_reset(self):
        at=self.app()
        at.radio(key="input_source").set_value("自定义输入").run()
        at.radio(key="baseline_source").set_value("直接输入基准率").run()
        self.assertIsNone(at.number_input(key="custom_direct_n0").value)
        at.number_input(key="custom_direct_n0").set_value(0.)
        self.submit(at)
        self.assertEqual(at.metric[0].value,"0.00")
        self.assertTrue((at.session_state["result"]["grid"].rate_kg_n_ha==0).all())
        at.button(key="reset_demo").click().run()
        self.assert_clean(at)
        self.assertEqual(at.metric[0].value,"753.84")

    def test_saved_reference_survives_recalculation_and_cost_changes(self):
        at=self.app()
        at.button(key="save_reference").click().run()
        saved=at.session_state["reference"]["manifest"]["parameters"].copy()
        at.slider(key="demo_k").set_value(.25)
        at.number_input(key="demo_price").set_value(.7)
        at.number_input(key="demo_frac").set_value(50.)
        self.submit(at)
        result=at.session_state["result"]
        self.assertEqual(at.session_state["reference"]["manifest"]["parameters"],saved)
        self.assertEqual(result["manifest"]["parameters"]["response_k"],.25)
        self.assertEqual(result["manifest"]["parameters"]["product_price_eur_kg"],.7)
        self.assertAlmostEqual(result["summary"]["product_amount_kg"],result["summary"]["total_n_kg"]/.5,places=7)


if __name__=="__main__":unittest.main()
