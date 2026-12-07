"""Original analysis assets, evidence rules, and task-required page integration."""
from pathlib import Path
from io import BytesIO
import base64,json,sys,unittest,zipfile
import numpy as np
from PIL import Image

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from m3m.platform import *
from m3m.visualization import load_layers,scalar_png
from m3m.management import generate_management_report,management_table

class AnalysisData(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.meta=load_catalog()[0];cls.grid,cls.prepared,cls.cfg,cls.sha=load_dataset(cls.meta)
        cls.layers,cls.arrays=load_layers(cls.meta)

    def test_twelve_real_layers_and_original_statistics(self):
        group=[x['group'] for x in self.layers['layers']]
        self.assertEqual([group.count(x) for x in ['multispectral','index','growth']],[7,3,2])
        ndre=next(x for x in self.layers['layers'] if x['id']=='ndre')
        self.assertAlmostEqual(ndre['statistics']['mean'],.31094156123260996)
        self.assertEqual(ndre['statistics']['valid_pixels'],43080137)
        self.assertTrue(set(np.unique(self.arrays['growth_class'][np.isfinite(self.arrays['growth_class'])]))<={1,2,3,4,5})
        self.assertAlmostEqual(sum(x['area_percent'] for x in self.layers['growth_class_areas']),100,places=6)
        bounds=self.layers['bounds_wgs84'];bbox=self.grid.total_bounds
        self.assertLessEqual(bounds[0],bbox[0]);self.assertLessEqual(bounds[1],bbox[1])
        self.assertGreaterEqual(bounds[2],bbox[2]);self.assertGreaterEqual(bounds[3],bbox[3])

    def test_display_mask_is_transparent_and_values_unchanged(self):
        values=np.array([[np.nan,1],[3,5]],dtype=float);before=values.copy()
        image=Image.open(BytesIO(scalar_png(values,0,100,True)))
        self.assertEqual(image.getpixel((0,0))[3],0)
        self.assertEqual(image.getpixel((1,0))[3],255)
        self.assertTrue(np.array_equal(values,before,equal_nan=True))
        with self.assertRaises(ValueError):scalar_png(values,1,1)

    def test_review_evidence_drives_recommendations_not_grid_id(self):
        report=generate_management_report(self.grid,self.meta,self.layers)
        records={x['grid_id']:x for x in report['items']}
        self.assertIn('EDGE_BACKGROUND',records[176]['rule_ids'])
        self.assertIn('MASK_SENSITIVE',records[212]['rule_ids'])
        self.assertEqual(records[241]['title'],'先复核影像质量')
        self.assertIn('PERSISTENT_LOW',records[241]['rule_ids'])
        self.assertEqual(records[58]['rule_ids'],['COVERAGE'])
        altered=self.grid.copy();altered.loc[altered.region_id==176,'edge5_percentile']=8
        changed=generate_management_report(altered,self.meta,self.layers)
        self.assertNotIn('EDGE_BACKGROUND',next(x for x in changed['items'] if x['grid_id']==176)['rule_ids'])

    def test_all_grids_have_management_plan_evidence_and_rate_suggestion(self):
        result=run_scenario(self.grid,self.prepared,self.meta,PrescriptionParameters(70),
            input_mode='custom',budget_mode='direct',data_fingerprint=self.sha)
        report=result['management'];table=management_table(report)
        self.assertEqual(report['grid_count'],331)
        self.assertTrue(all(x['management_plan'].strip() for x in report['items']))
        self.assertTrue(all(x['evidence'] for x in report['items']))
        self.assertTrue(all(x['scenario_action'] for x in report['items']))
        self.assertEqual(len(table),331)
        self.assertTrue({'管理计划','依据','建议'}<=set(table.columns))
        self.assertNotIn('建议行动',table.columns)

    def test_zero_budget_advice_and_export_match(self):
        result=run_scenario(self.grid,self.prepared,self.meta,PrescriptionParameters(0),input_mode='custom',budget_mode='direct',data_fingerprint=self.sha)
        self.assertTrue(any('N₀为0' in x for x in result['management']['global_actions']))
        archive=zipfile.ZipFile(BytesIO(export_files(result,self.prepared)['prescription_bundle.zip']))
        report=json.loads(archive.read('management_advice.json'))
        self.assertEqual(report['grid_count'],331)
        self.assertTrue(all(x['scenario_rate_kg_n_ha']==0 for x in report['items']))
        self.assertIn('management_advice.csv',archive.namelist())

    def test_region_aggregation_uses_physical_area(self):
        subset=self.grid[self.grid.region_id.isin([176,212,241])]
        s=summarize_region(subset)
        self.assertEqual(s['grid_count'],3)
        self.assertAlmostEqual(s['area_ha'],subset.field_area_m2.sum()/10000)
        self.assertAlmostEqual(s['area_weighted_ndre_grid_median'],float(np.dot(subset.field_area_m2,subset.ndre_median)/subset.field_area_m2.sum()))
        with self.assertRaises(ValueError):summarize_region(self.grid.iloc[0:0])


class AnalysisUI(unittest.TestCase):
    def app(self):
        from streamlit.testing.v1 import AppTest
        return AppTest.from_file(str(ROOT/'app/streamlit_app.py'),default_timeout=30).run()
    def clean(self,app):
        self.assertEqual(len(app.exception),0,[x.message for x in app.exception])
        self.assertEqual(len(app.error),0,[x.value for x in app.error])

    def test_all_imagery_and_growth_layers_without_prescription(self):
        app=self.app();self.clean(app)
        self.assertNotIn('result',app.session_state)
        for page,widget,choices in [('多光谱影像','layer_multispectral',['red','green','nir','rededge','false_color','rededge_color','rgb_registered']),('植被指数','layer_index',['ndvi','ndre','evi2']),('长势分布','layer_growth',['growth_score','growth_class'])]:
            app.radio(key='workspace_page').set_value(page).run()
            for choice in choices:
                app.selectbox(key=widget).set_value(choice).run();self.clean(app)
                # Validate the actual browser-bound spec, not just the Python
                # page execution: data: URLs must never become @@= accessors.
                chart=app.get('deck_gl_json_chart')[0].proto
                spec=json.loads(chart.json)
                image=next(x for x in spec['layers'] if x['id']=='raster_preview')['image']
                self.assertTrue(image.startswith('data:image/png;base64,'))
                content=base64.b64decode(image.split(',',1)[1],validate=True)
                with Image.open(BytesIO(content)) as png:
                    self.assertEqual(png.format,'PNG')
                    self.assertGreater(png.width,0)

    def test_management_and_multi_grid_query(self):
        app=self.app()
        app.radio(key='workspace_page').set_value('风险与管理建议').run();self.clean(app)
        self.assertEqual(app.metric[0].value,'3 grids')
        app.radio(key='workspace_page').set_value('区域查询与统计').run()
        app.radio(key='query_kind').set_value('自选网格').run();self.clean(app)
        self.assertEqual(app.metric[0].value,'3 grids')
        app.multiselect(key='query_ids').set_value([]).run();self.clean(app)
        self.assertTrue(any('No grids match' in x.value for x in app.info))

    def test_submitted_custom_inputs_survive_page_navigation(self):
        app=self.app();app.radio(key='workspace_page').set_value('变量施氮').run()
        app.radio(key='input_source').set_value('自定义输入').run()
        for name,value in [('custom_yadj',0.),('custom_prior',40.),('custom_other',20.)]:app.number_input(key=name).set_value(value)
        app.button(key='generate_prescription').click().run();self.clean(app)
        app.radio(key='workspace_page').set_value('植被指数').run();self.clean(app)
        app.radio(key='workspace_page').set_value('变量施氮').run();self.clean(app)
        self.assertEqual(app.radio(key='input_source').value,'自定义输入')
        self.assertEqual(app.number_input(key='custom_prior').value,40.)
        self.assertEqual(app.number_input(key='custom_other').value,20.)
        self.assertEqual(app.session_state['result']['summary']['n0_kg_n_ha'],70)

if __name__=='__main__':unittest.main()
