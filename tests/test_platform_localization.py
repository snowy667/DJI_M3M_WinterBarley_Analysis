"""Bilingual presentation, stable selections and localized evidence exports."""
from io import BytesIO
from pathlib import Path
import json
import re
import sys
import unittest

import numpy as np
import pandas as pd

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from m3m.platform_translate import season_label
from m3m.platform import export_files,load_catalog,load_dataset,run_scenario
from m3m.prescription import PrescriptionParameters

HAN=re.compile(r'[\u3400-\u9fff]')
WEEK=re.compile(r'第[一二三四五六七八九十0-9]+周|\bweek\s*\d',re.I)
PAGES=['多光谱影像','植被指数','长势分布','区域查询与统计','风险与管理建议','变量施氮']


class PresentationData(unittest.TestCase):
    def test_exports_translate_evidence_without_changing_numbers_or_source(self):
        meta=load_catalog()[0];grid,prepared,_,sha=load_dataset(meta)
        result=run_scenario(grid,prepared,meta,PrescriptionParameters(70),input_mode='custom',budget_mode='direct',data_fingerprint=sha)
        original=result['grid'].copy()
        original_report=json.dumps(result['management'],ensure_ascii=False)
        english=export_files(result,prepared,language='en')
        chinese=export_files(result,prepared,language='zh')
        for name in ['prescription.csv','prescription.geojson','scenario.json','management_advice.csv','management_advice.json','management_advice.md','README.txt']:
            self.assertIsNone(HAN.search(english[name].decode('utf-8-sig')),name)
            self.assertIsNone(WEEK.search(chinese[name].decode('utf-8-sig')),name)
        en=pd.read_csv(BytesIO(english['prescription.csv']))
        zh=pd.read_csv(BytesIO(chinese['prescription.csv']))
        np.testing.assert_array_equal(en.rate_kg_n_ha,zh.rate_kg_n_ha)
        pd.testing.assert_frame_equal(result['grid'],original)
        self.assertEqual(json.dumps(result['management'],ensure_ascii=False),original_report)
        report=json.loads(english['management_advice.json'])
        self.assertEqual(report['items'][0]['grid_id'],176)
        self.assertIn('EDGE_BACKGROUND',report['items'][0]['rule_ids'])
        self.assertEqual(season_label(meta,'en'),'Spring 2024')
        self.assertEqual(season_label(meta,'zh'),'2024年春季')


class PresentationUI(unittest.TestCase):
    def app(self):
        from streamlit.testing.v1 import AppTest
        return AppTest.from_file(str(ROOT/'app/streamlit_app.py'),default_timeout=30).run()

    def visible_text(self,app):
        for kind in ['title','header','subheader','markdown','caption','info','warning','success','error','metric',
                     'radio','selectbox','multiselect','checkbox','slider','number_input','button','tab','expander','download_button']:
            for element in app.get(kind):
                for attr in ['value','label','help','placeholder','options','delta']:
                    if attr=='value' and kind in ['radio','selectbox','multiselect']:continue
                    try:value=getattr(element,attr)
                    except (AttributeError,KeyError):continue
                    for text in value if isinstance(value,list) else [value]:
                        if isinstance(text,str):yield text
        for table in app.dataframe:
            yield from [str(x) for x in table.value.columns]
            for value in table.value.select_dtypes(include=['str','object']).stack().unique():
                if isinstance(value,str):yield value
        for chart in app.get('deck_gl_json_chart'):
            yield chart.proto.tooltip
            spec=json.loads(chart.proto.json)
            for layer in spec['layers']:
                if layer['id'] in ['analysis_grid','prescription']:
                    for feature in layer['data']['features']:
                        p=feature['properties']
                        yield p.get('risk_label',p.get('tooltip_source',''))
        for chart in app.get('plotly_chart'):
            spec=json.loads(chart.proto.spec)
            def strings(value):
                if isinstance(value,str):yield value
                elif isinstance(value,list):
                    for item in value:yield from strings(item)
                elif isinstance(value,dict):
                    for item in value.values():yield from strings(item)
            yield from strings(spec['layout'])
            for trace in spec['data']:
                for key in ['name','hovertemplate','x','y']:yield from strings(trace.get(key))

    def test_all_pages_in_both_languages_have_clean_public_text(self):
        app=self.app()
        self.assertEqual(app.session_state['ui_language'],'en')
        self.assertEqual(app.button(key='toggle_language').label,'Chinese')
        self.assertEqual(app.selectbox(key='dataset').options,['Spring 2024 · EC30'])
        for locale in ['en','zh']:
            if locale=='zh':app.button(key='toggle_language').click().run()
            for page in PAGES:
                app.radio(key='workspace_page').set_value(page).run()
                self.assertEqual(len(app.exception),0,[x.message for x in app.exception])
                for text in self.visible_text(app):
                    self.assertIsNone(WEEK.search(text),(locale,page,text))
                    if locale=='en' and text!='中文':self.assertIsNone(HAN.search(text),(page,text))
                badge='Spring 2024' if locale=='en' else '2024年春季'
                self.assertTrue(any('pill' in x.value and badge in x.value for x in app.markdown))
        self.assertEqual(app.button(key='toggle_language').label,'English')

    def test_switch_preserves_custom_inputs_result_and_selection(self):
        app=self.app();app.radio(key='workspace_page').set_value('变量施氮').run()
        app.radio(key='input_source').set_value('自定义输入').run()
        for key,value in [('yadj',5.),('prior',40.),('other',10.)]:app.number_input(key='custom_'+key).set_value(value)
        app.slider(key='custom_k').set_value(.75)
        app.button(key='generate_prescription').click().run()
        summary=app.session_state['result']['summary'].copy()
        app.selectbox(key='grid_selection').set_value(212).run()
        for _ in range(4):
            app.button(key='toggle_language').click().run()
            self.assertEqual(len(app.exception),0)
            self.assertEqual(app.radio(key='workspace_page').value,'变量施氮')
            self.assertEqual(app.radio(key='input_source').value,'自定义输入')
            self.assertEqual(app.number_input(key='custom_prior').value,40.)
            self.assertEqual(app.slider(key='custom_k').value,.75)
            self.assertEqual(app.selectbox(key='grid_selection').value,212)
            self.assertEqual(app.session_state['result']['summary'],summary)

    def test_query_and_layer_selection_survive_language_toggle(self):
        app=self.app();app.selectbox(key='layer_multispectral').set_value('rgb_registered').run()
        app.button(key='toggle_language').click().run()
        self.assertEqual(app.selectbox(key='layer_multispectral').value,'rgb_registered')
        app.radio(key='workspace_page').set_value('区域查询与统计').run()
        app.radio(key='query_kind').set_value('按风险等级').run()
        app.multiselect(key='query_risk').set_value(['较高相对风险区','中等相对风险区']).run()
        app.button(key='toggle_language').click().run()
        self.assertEqual(len(app.exception),0)
        self.assertEqual(app.multiselect(key='query_risk').value,['较高相对风险区','中等相对风险区'])
        self.assertEqual(app.metric[0].value,'13 grids')


if __name__=='__main__':unittest.main()
