"""Local winter-barley prescription workbench."""
from dataclasses import asdict
from html import escape
from pathlib import Path
import json
import sys

import numpy as np
import pandas as pd
import plotly.express as px
import pydeck as pdk
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"src"))
sys.path.insert(0, str(ROOT/"app"))
from m3m.platform import BudgetInputs, export_files, grouped_totals, load_catalog, load_dataset, project_path, run_scenario
from m3m.prescription import PrescriptionParameters
from analysis_views import observation_page,management_page,region_page
from localization import label_formatter,t,language,data_t,frame_t,season_t,toggle_language
from grid_labels import (visual_grid_ids,visual_grid_frame,grid_label_formatter,
                         review_note_for_display,clear_pending_review_notes)

st.session_state.setdefault("ui_language","en")

st.set_page_config(page_title=t("Winter Barley Visualization"), layout="wide", initial_sidebar_state="expanded")
st.html("""<style>
.block-container{padding-top:2rem;padding-bottom:2rem;max-width:1600px}
h1{font-size:2.1rem!important;letter-spacing:-.04em!important}
h2{font-size:1.25rem!important}h3{font-size:1.05rem!important}
[data-testid="stSidebar"]{border-right:1px solid #dce4d6}
[data-testid="stMetric"]{background:white;border:1px solid #e0e6da;border-radius:12px;padding:16px}
[data-testid="stMetricValue"]{font-size:1.45rem}
button[kind="primary"]{border-radius:8px}
.eyebrow{font-size:12px;color:#63826a;letter-spacing:.16em;font-weight:700;margin-bottom:6px}
.intro{color:#69786e;font-size:15px;margin-top:-4px;margin-bottom:20px}
.pill{background:#e6efdf;color:#3e6748;border-radius:20px;padding:5px 12px;font-size:12px;margin-right:6px}
</style>""")


@st.cache_data(show_spinner=False)
def cached_dataset(metadata, grid_mtime, scenario_mtime):
    """缓存网格、邻格权重和情景配置；两个修改时间用于识别输入文件更新。"""
    return load_dataset(metadata)


def reset_demo():
    """清除当前表单草稿、结果和对照状态，再恢复演示输入模式及预算模式。"""
    for key in list(st.session_state):
        if key.startswith(("demo_", "custom_")) or key in ("result", "last_context", "input_error", "reference", "input_draft"):
            del st.session_state[key]
    st.session_state.input_source = "演示情景"
    st.session_state.baseline_source = "按氮预算计算"


def input_panel(metadata, config):
    """收集基准氮量、分配系数、限幅、肥料和成本参数；通过 Streamlit 表单提交，并将未知自定义值保持为空。"""
    draft=st.session_state.get('input_draft')
    draft_mode=draft['input_mode'] if draft else 'demo'
    draft_baseline=draft['baseline_mode'] if draft else 'budget'
    with st.sidebar:
        st.markdown(t("### 计算参数"))
        source = st.radio(t("输入来源"), ["演示情景", "自定义输入"], index=0 if draft_mode=='demo' else 1,key="input_source", horizontal=True, format_func=label_formatter())
        st.button(t("恢复演示参数"), on_click=reset_demo, key='reset_demo',width="stretch")
        baseline = st.radio(t("基准量来源"), ["按氮预算计算", "直接输入基准率"],index=0 if draft_baseline=='budget' else 1,key="baseline_source", format_func=label_formatter())
        demo=source=='演示情景';prefix='demo_' if demo else 'custom_'
        values={}
        if draft and draft_mode==('demo' if demo else 'custom'):
            values={'k':draft['response_k'],'cap':round(draft['maximum_adjustment']*100),
                    'mode':'总量平衡' if draft['budget_mode']=='equal_total' else '直接比例',
                    'frac':draft['product_n_fraction']*100,'price':draft['product_price_eur_kg'],
                    'uniformop':draft['uniform_operation_eur_ha'],'variableop':draft['variable_operation_eur_ha'],
                    'direct_n0':draft['direct_n0']}
            if draft['budget'] is not None:
                budget=draft['budget'];values.update(crop=budget.crop_need,nmin=budget.credited_nmin,
                    yadj=budget.yield_adjustment,prior=budget.prior_n,other=budget.other_credits,yield_=budget.target_yield_t_ha)
                values['yield']=values.pop('yield_')
        def number(label,min_value=None,max_value=None,value='min',step=None,**kwargs):
            """优先恢复当前输入草稿中的值，再创建带中英文标签的数值控件。"""
            value=values.get(kwargs['key'][len(prefix):],value)
            return st.number_input(t(label),min_value,max_value,value,step,**kwargs)
        b = config["scenario_budget"]
        dp = config["default_parameters"]
        st.caption(t("演示输入含已施氮60、其他扣减0的假设。" if demo else "管理记录未知时保持空白；填写数值表示本次计算采用该输入。"))
        with st.form("scenario_form", border=False):
            budget = None
            direct_n0 = None
            if baseline == "按氮预算计算":
                with st.expander(t("氮预算与产量记录"), expanded=not demo):
                    st.caption(t("预算各项单位为kg N/ha；目标产量单位为t/ha。"))
                    crop = number(t("作物氮需求参考值"), min_value=0., max_value=10000., value=float(b["crop_need_kg_n_ha"]), step=5., key=prefix+"crop")
                    nmin = number(t("可计入土壤供氮"), min_value=0., max_value=10000., value=float(b["credited_regional_nmin_kg_n_ha"]), step=5., key=prefix+"nmin", help=t("当前50来自区域Nmin参考，已完成深层折算。"))
                    yadj = number(t("产量调整值"), min_value=-1000., max_value=10000., value=float(b["yield_adjustment_kg_n_ha"]) if demo else None, step=5., key=prefix+"yadj", placeholder=t("请填写调整值"), help=t("相对参考产量的氮需求调整，由用户明确给定；可为0。"))
                    prior = number(t("航飞前已施氮量"), min_value=0., max_value=10000., value=float(b["assumed_already_applied_n_kg_n_ha"]) if demo else None, step=5., key=prefix+"prior", placeholder=t("可选"))
                    other = number(t("其他供氮扣减"), min_value=0., max_value=10000., value=float(b["other_credits_kg_n_ha"]) if demo else None, step=5., key=prefix+"other", placeholder=t("可选"), help=t("需核对前茬、有机肥等项目是否已计入其他参考值，避免重复扣减。"))
                    target = number(t("目标产量记录 · t/ha"), min_value=0.1, max_value=3000., value=7. if demo else None, step=.1, key=prefix+"yield", placeholder=t("可选"),help=t("参考产量为7.0 t/ha。目标产量仅随方案记录；计算采用上方明确输入的产量调整值。"))
                budget = BudgetInputs(crop, yadj, nmin, other, prior, target)
            else:
                direct_n0 = number(t("基准率 N₀ · kg N/ha"), min_value=0., max_value=10000., value=float(dp["n0_kg_n_ha"]) if demo else None, step=5., key=prefix+"direct_n0", placeholder=t("请填写基准率"))
                st.caption(t("该模式直接采用给定N₀，预算扣减项不再参与本次计算。"))
            st.markdown(t("**空间分配**"))
            k = st.slider(t("NDRE响应系数 k"), 0., 2., values.get('k',float(dp["response_k"])), .05, key=prefix+"k")
            cap = st.slider(t("最大调整幅度 ±d · %"), 0, 50, values.get('cap',round(dp["maximum_adjustment"]*100)), 5, key=prefix+"cap")
            mode = st.selectbox(t("全田预算模式"), ["总量平衡", "直接比例"],index=0 if values.get('mode','总量平衡')=='总量平衡' else 1,key=prefix+"mode", help=t("总量平衡保持全田氮量等于N₀×田内面积；直接比例允许总量变化。"), format_func=label_formatter())
            with st.expander(t("肥料产品与成本")):
                frac = number(t("产品含氮率 · %"), 1., 100., float(dp["product_n_fraction"]*100), 1., key=prefix+"frac")
                price = number(t("产品单价 · EUR/kg"), 0., 1000., float(dp["product_price_eur_kg"]), .05, key=prefix+"price")
                uniform_op = number(t("均匀作业费 · EUR/ha"), 0., 10000., float(dp["uniform_operation_eur_ha"]), 1., key=prefix+"uniformop")
                variable_op = number(t("变量作业费 · EUR/ha"), 0., 10000., float(dp["variable_operation_eur_ha"]), 1., key=prefix+"variableop")
            submitted = st.form_submit_button(t("生成处方"),key='generate_prescription', type="primary", width="stretch")
        return dict(input_mode="demo" if demo else "custom", baseline_mode="budget" if budget is not None else "direct",
                    budget=budget, direct_n0=direct_n0, response_k=k, maximum_adjustment=cap/100,
                    budget_mode="equal_total" if mode=="总量平衡" else "raw_ratio", product_n_fraction=frac/100,
                    product_price_eur_kg=price, uniform_operation_eur_ha=uniform_op, variable_operation_eur_ha=variable_op,
                    submitted=submitted)


def color_scale(value, low, high):
    """把数值裁剪到显示范围后，在蓝、黄、红三个颜色节点之间线性插值，生成网格填充色。"""
    z = float(np.clip((value-low)/(high-low), 0, 1)) if high>low else .5
    stops = np.array([[44,105,154], [238,231,169], [185,72,48]])
    j = min(int(z*2), 1)
    return list(np.round(stops[j]+(stops[j+1]-stops[j])*(z*2-j)).astype(int)) + [235]


def select_grid_from_map():
    """读取地图选中要素的原始网格编号，并写入会话状态供详情面板使用。"""
    objects=st.session_state.get("field_map",{}).get("selection",{}).get("objects",{}).get("prescription",[])
    if objects:
        selected=objects[0].get("properties",{}).get("region_id")
        if selected is not None:
            st.session_state.grid_selection=int(selected)


def map_view(result):
    """按所选属性给网格着色，显示交互地图和单格处方详情；插值格还会列出来源格、权重和贡献。"""
    grid = result["grid"]
    s = result["summary"]
    display_ids=visual_grid_ids(grid)
    field, details = st.columns([2.1, 1], gap="large")
    with field:
        layer_name = st.segmented_control(t("显示图层"), ["施氮率", "调整比例", "原风险分区", "赋值来源", "NDRE"], default="施氮率", key="map_layer", format_func=label_formatter()) or "施氮率"
        payload = json.loads(grid.to_json(drop_id=True, na="null"))
        for f in payload["features"]:
            p=f["properties"]
            p["visual_grid_id"]=display_ids[int(p["region_id"])]
            if layer_name=="原风险分区":
                color={0:[193,199,194,235],1:[186,213,192,235],2:[236,182,82,235],3:[190,72,65,235]}[p["risk_code"]]
            elif layer_name=="赋值来源":
                color=[80,142,112,235] if p["eligible"] else [226,174,84,235]
            elif layer_name=="NDRE":
                color=color_scale(p["ndre_median"],float(grid.ndre_median.min()),float(grid.ndre_median.max()))
            elif layer_name=="调整比例":
                color=color_scale(p["adjustment_delta"],-s["maximum_adjustment"],s["maximum_adjustment"])
            else:
                color=color_scale(p["rate_kg_n_ha"],s["n0_kg_n_ha"]*(1-s["maximum_adjustment"]),s["n0_kg_n_ha"]*(1+s["maximum_adjustment"]))
            p["fill_color"]=[int(x) for x in color]
            p["tooltip_rate"]=f'{p["rate_kg_n_ha"]:.2f}'
            p["tooltip_product"]=f'{p["product_rate_kg_ha"]:.2f}'
            p["tooltip_ndre"]=f'{p["ndre_median"]:.4f}'
            p["tooltip_source"]=t("NDRE直接计算" if p["eligible"] else "邻格插值")
        bounds=grid.total_bounds
        layer=pdk.Layer("GeoJsonLayer",data=payload,id="prescription",filled=True,stroked=True,
                        get_fill_color="properties.fill_color",get_line_color=[255,255,255,180],
                        line_width_min_pixels=.6,pickable=True,auto_highlight=True)
        deck=pdk.Deck(layers=[layer],initial_view_state=pdk.ViewState(latitude=float((bounds[1]+bounds[3])/2),longitude=float((bounds[0]+bounds[2])/2),zoom=15.9,pitch=0),map_style=None,
                      tooltip={"text":t("网格 {visual_grid_id}\n施氮率 {tooltip_rate} kg N/ha\n产品率 {tooltip_product} kg/ha\nNDRE {tooltip_ndre}\n{tooltip_source}")})
        st.pydeck_chart(deck,height=550,on_select=select_grid_from_map,selection_mode="single-object",key="field_map")
        st.caption(t('地图网格编号按原有顺序从1连续显示，原始数据编号保持不变。'))
        if layer_name=="原风险分区":
            st.caption(t("红：较高相对风险　黄：中等相对风险　青：常规观察　灰：覆盖不足未分级"))
        elif layer_name=="赋值来源":
            st.caption(t("绿：NDRE直接计算243格　橙：邻格插值88格"))
        elif layer_name=="NDRE":
            st.caption(t("蓝 → 黄 → 红：NDRE由低到高。低覆盖格NDRE仅作描述。"))
        else:
            st.caption(t("蓝 → 黄 → 红：由低到高。拖动或滚轮缩放，点击网格查看详情。当前图层无需在线底图。"))
        if layer_name in ("施氮率","调整比例","NDRE"):
            if layer_name=="施氮率":low,high,unit=s["n0_kg_n_ha"]*(1-s["maximum_adjustment"]),s["n0_kg_n_ha"]*(1+s["maximum_adjustment"]),"kg N/ha"
            elif layer_name=="调整比例":low,high,unit=-s["maximum_adjustment"]*100,s["maximum_adjustment"]*100,"%"
            else:low,high,unit=float(grid.ndre_median.min()),float(grid.ndre_median.max()),"NDRE"
            st.html('<div style="height:8px;border-radius:4px;background:linear-gradient(90deg,#2c699a,#eee7a9,#b94830)"></div>')
            st.caption(t(f"色标范围：{low:.3f} — {high:.3f} {unit}"))
    with details:
        st.markdown(t("### 网格详情"))
        ids=grid.region_id.astype(int).tolist()
        if st.session_state.get("grid_selection") not in ids:st.session_state.grid_selection=176 if 176 in ids else ids[0]
        rid=st.selectbox(t("网格编号"),ids,key="grid_selection",format_func=grid_label_formatter(display_ids))
        row=grid.loc[grid.region_id==rid].iloc[0]
        st.metric(t("施氮率 · kg N/ha"),t(f"{row.rate_kg_n_ha:.2f}"))
        st.write(t(f"**{row.risk_class}** · {'NDRE直接计算' if row.eligible else '邻格插值'}"))
        st.write(t(f"田内面积：{row.field_area_m2:.2f} m²  \n纯氮量：{row.amount_kg_n:.3f} kg N  \n肥料产品率：{row.product_rate_kg_ha:.2f} kg/ha  \nNDRE中位数：{row.ndre_median:.4f}  \n影像覆盖率：{row.coverage_fraction:.1%}"))
        review_note=review_note_for_display(row.review_note)
        if review_note:st.caption(t(review_note))
        if not row.eligible:
            st.markdown(t("**插值来源**"))
            sourceids=[int(x) for x in row.source_neighbor_ids.split(";")]
            weights=[float(x) for x in row.source_neighbor_weights.split(";")]
            lookup=grid.set_index("region_id")
            frame=pd.DataFrame({"源格":sourceids,"权重":weights,"源率":lookup.loc[sourceids,"rate_kg_n_ha"].to_numpy()})
            frame["贡献"]=frame["权重"]*frame["源率"]
            frame=visual_grid_frame(frame,display_ids)
            st.dataframe(frame_t(frame),hide_index=True,width="stretch",column_config={t("权重"):st.column_config.NumberColumn(format="%.4f"),t("源率"):st.column_config.NumberColumn(format="%.2f"),t("贡献"):st.column_config.NumberColumn(format="%.2f")})
            st.caption(t(f"第{int(row.search_radius_cells)}圈；全部源来自原合格格。"))


def comparisons_view(result):
    """展示均匀、直接比例和总量平衡方案的氮量与成本，并保存固定方案供后续差值比较。"""
    names={"uniform":"均匀施肥", "raw_ratio":"直接比例", "equal_total":"总量平衡"}
    frame=result["comparisons"].copy()
    frame["方案"]=frame["mode"].map(lambda value:t(names[value]))
    a,b=st.columns(2)
    with a:
        fig=px.bar(frame,x="方案",y="total_n_kg",color="方案",color_discrete_sequence=["#a8b7a0","#cfa35c","#397a5b"],labels={"方案":t("方案"),"total_n_kg":t("全田纯氮量 / kg N")},text_auto=".2f")
        fig.update_layout(showlegend=False,margin=dict(l=10,r=10,t=20,b=10),height=300,paper_bgcolor="rgba(0,0,0,0)")
        st.plotly_chart(fig,width="stretch")
    with b:
        melted=frame.melt(id_vars="方案",value_vars=["material_cost_eur","operation_cost_eur"],var_name="组成",value_name="EUR")
        melted["组成"]=melted["组成"].map(lambda value:t({"material_cost_eur":"材料费","operation_cost_eur":"作业费"}[value]))
        fig=px.bar(melted,x="方案",y="EUR",color="组成",color_discrete_sequence=["#397a5b","#cfa35c"],labels={'方案':t('方案'),'组成':t('组成')})
        fig.update_layout(margin=dict(l=10,r=10,t=20,b=10),height=300,paper_bgcolor="rgba(0,0,0,0)",legend=dict(orientation="h",y=1.12))
        st.plotly_chart(fig,width="stretch")
    st.dataframe(frame_t(frame[["方案","total_n_kg","product_amount_kg","material_cost_eur","operation_cost_eur","total_cost_eur"]].rename(columns={"total_n_kg":"纯氮 kg N","product_amount_kg":"产品 kg","material_cost_eur":"材料费 EUR","operation_cost_eur":"作业费 EUR","total_cost_eur":"总成本 EUR"})),hide_index=True,width="stretch")
    st.caption(t("三种方案使用相同N₀、产品和单价；均匀方案使用均匀作业费，其余使用变量作业费。成本未包含产量收入。"))
    st.divider()
    if st.button(t("将当前方案固定为对照"),key="save_reference"):
        st.session_state.reference=dict(dataset_id=result["manifest"]["dataset_id"],manifest=result["manifest"],rates=result["grid"][["region_id","rate_kg_n_ha"]].copy())
    reference=st.session_state.get("reference")
    if reference and reference["dataset_id"]==result["manifest"]["dataset_id"]:
        refsummary=reference["manifest"]["summary"]
        c1,c2,c3=st.columns(3)
        c1.metric(t("较固定方案的氮量差 · kg N"),t(f"{result['summary']['total_n_kg']-refsummary['total_n_kg']:+.3f}"))
        c2.metric(t("较固定方案的成本差 · EUR"),t(f"{result['summary']['total_cost_eur']-refsummary['total_cost_eur']:+.2f}"))
        merged=result["grid"].merge(reference["rates"],on="region_id",suffixes=("","_reference"))
        difference=merged.rate_kg_n_ha-merged.rate_kg_n_ha_reference
        c3.metric(t("最大单格率差 · kg N/ha"),t(f"{abs(difference).max():.3f}"))
        st.caption(t("固定方案参数："+json.dumps(reference["manifest"]["parameters"],ensure_ascii=False)))
    else:st.caption(t("先固定一个方案，再改变输入并重新生成，即可查看两次计算的差异。"))


def export_view(result,prepared):
    """调用统一导出函数生成 ZIP、CSV 和 GeoJSON，同时显示分区汇总及可筛选的逐格明细。"""
    files=export_files(result,prepared,language=language())
    display_ids=visual_grid_ids(result["grid"])
    date=result["manifest"]["observation_date"]
    cols=st.columns(3)
    cols[0].download_button(t("下载完整方案 ZIP"),files["prescription_bundle.zip"],f"prescription_{date}.zip","application/zip",type="primary",on_click="ignore",width="stretch")
    cols[1].download_button(t("下载逐格 CSV"),files["prescription.csv"],f"prescription_{date}.csv","text/csv",on_click="ignore",width="stretch")
    cols[2].download_button(t("下载 GeoJSON"),files["prescription.geojson"],f"prescription_{date}.geojson","application/geo+json",on_click="ignore",width="stretch")
    st.caption(t("ZIP包含逐格率、WGS84空间数据、输入和来源记录、求解过程及插值权重。产品率与纯氮率分别输出；通用GIS文件的设备导入尚未验证。"))
    group=grouped_totals(result["grid"]).rename(columns={"risk_class":"原风险等级","assignment_method":"赋值方式","grid_count":"格数","area_ha":"田内面积 ha","total_n_kg":"纯氮 kg N","product_kg":"产品 kg","weighted_rate":"面积加权率 kg N/ha"})
    group["赋值方式"]=group["赋值方式"].map({"ndre_scenario":"NDRE计算","neighbor_interpolation":"邻格插值"})
    st.markdown(t("### 分区汇总"))
    st.dataframe(frame_t(group),hide_index=True,width="stretch")
    st.markdown(t("### 逐格明细"))
    filter_name=st.selectbox(t("查看范围"),["全部网格","NDRE直接计算","邻格插值"],key="table_filter", format_func=label_formatter())
    g=result["grid"]
    if filter_name=="NDRE直接计算":g=g[g.eligible]
    elif filter_name=="邻格插值":g=g[~g.eligible]
    columns={"region_id":"编号","risk_class":"原风险等级","ndre_median":"NDRE中位数","rate_kg_n_ha":"施氮率 kg N/ha","product_rate_kg_ha":"产品率 kg/ha","field_area_m2":"田内面积 m²","amount_kg_n":"纯氮量 kg N","source_neighbor_ids":"插值源格","review_note":"核查备注"}
    table=visual_grid_frame(g[list(columns)].rename(columns=columns),display_ids)
    table=clear_pending_review_notes(table)
    st.dataframe(frame_t(table),hide_index=True,width="stretch",height=350)


def method_view(metadata,grid,result,config):
    """展示输入来源、计算公式和适用边界；总量平衡模式下还列出求解迭代与残差记录。"""
    st.markdown(t("### 数据覆盖与参考资料"))
    st.write(t(f"**{metadata['title']}** · {metadata['date']} · {metadata['crop']} · {metadata['growth_stage']}"))
    st.write(t(f"田内面积 **{grid.field_area_m2.sum()/10000:.4f} ha**；原合格源 **{int(grid.eligible.sum())}格**；邻格赋值 **{int((~grid.eligible).sum())}格**。"))
    st.write(t(metadata["soil_reference"]))
    st.write(t(metadata["nmin_reference"]))
    st.write(t(metadata["rotation_reference"]))
    st.caption(t("当前可用影像仅2024年4月5日春季一期；其他季节需要接入对应影像与参数资料。"))
    st.markdown(t("### 计算关系"))
    st.latex(r"N_0=\max(0,B_{crop}+Y_{adj}-N_{min,credit}-C_{other}-N_{prior})")
    st.latex(r"q_j=(m-x_j)/m,\quad \Delta_j=\mathrm{clip}(kq_j+c,-d,d)")
    st.latex(r"\Delta_i=\sum_j W_{ij}\Delta_j,\quad R_i=N_0(1+\Delta_i),\quad M_i=a_iR_i")
    st.latex(r"R_{product,i}=R_i/\eta_N,\quad Q_i=M_i/\eta_N")
    st.write(t("m是243个原合格格NDRE中位数。低NDRE采用增加分配的规则；总量平衡通过求c保持全田预算。88格仅使用原合格邻格按有效覆盖面积归一化赋值，氮量按田内实际面积计算。"))
    if result:
        s=result["summary"]
        if s["budget_mode"]=="equal_total":
            st.success(t(f"预算平衡：{s['balance_iterations']}次迭代；总量差 {s['n_difference_kg']:.3e} kg N；容差 {s['balance_tolerance_kg_n']:.0e} kg N。"))
            st.dataframe(frame_t(result["trace"]),hide_index=True,width="stretch",height=220)
        else:st.info(t("当前为直接比例模式：c=0，允许全田氮量随NDRE分配发生变化。"))
    with st.expander(t("来源链接与本次参数")):
        for name,url in config["sources"].items():st.markdown(t(f"[{name}]({url})"))
        if result:st.json(data_t(result["manifest"]))


def prescription_page(metadata,grid,prepared,config,fingerprint):
    """管理处方表单的提交与结果状态，校验预算或直接基准量，调用情景计算引擎并组织地图、对照、导出和方法页面。"""
    dataset_id=metadata['id']
    controls=input_panel(metadata,config)
    st.session_state.input_draft={key:value for key,value in controls.items() if key!='submitted'}
    context=(dataset_id,controls["input_mode"],controls["baseline_mode"])
    changed=context!=st.session_state.get("last_context")
    if changed:
        st.session_state.result=None
        st.session_state.input_error=None
        st.session_state.last_context=context
    if controls["submitted"] or (changed and controls["input_mode"]=="demo"):
        st.session_state.result=None
        st.session_state.input_error=None
        try:
            if controls["baseline_mode"]=="budget":n0=controls["budget"].resolve()
            elif controls["direct_n0"] is None:raise ValueError("请填写基准率N₀；未知值不会自动作为0。")
            else:n0=controls["direct_n0"]
            keys=["response_k","maximum_adjustment","budget_mode","product_n_fraction","product_price_eur_kg","uniform_operation_eur_ha","variable_operation_eur_ha"]
            parameters=PrescriptionParameters(n0_kg_n_ha=n0,**{key:controls[key] for key in keys})
            st.session_state.result=run_scenario(grid,prepared,metadata,parameters,input_mode=controls["input_mode"],budget_mode=controls["baseline_mode"],budget_inputs=controls["budget"],data_fingerprint=fingerprint)
        except (ValueError,RuntimeError) as exc:st.session_state.input_error=str(exc)
    result=st.session_state.get("result")
    st.caption(t('演示预设采用已施氮60、其他扣减0的假设输入。表单提交后同步更新地图、统计与管理建议导出。'))
    if st.session_state.get("input_error"):st.error(t(st.session_state.input_error))
    if not result:
        st.info(t("请填写左侧参数并点击“生成处方”。自定义输入不会载入未知管理记录的演示值。"))
        with st.expander(t("当前数据和计算方法"),expanded=True):method_view(metadata,grid,None,config)
        return
    s=result["summary"]
    if s['n0_kg_n_ha']==0:
        budget=result['manifest']['budget_inputs']
        if budget:
            st.info(t(f"当前预算 N₀=max(0, {budget['crop_need']:g}+({budget['yield_adjustment']:g})−{budget['credited_nmin']:g}−{budget['other_credits']:g}−{budget['prior_n']:g})=0，故所有网格处方率为0。请核对输入与单位。"))
        else:st.info(t('当前直接输入N₀=0，故所有网格处方率为0。'))
    cols=st.columns(4)
    cols[0].metric(t("全田纯氮量 · kg N"),t(f"{s['total_n_kg']:,.2f}"),t(f"{s['n_difference_kg']:+.2f} 较均匀"),delta_color="off")
    cols[1].metric(t("肥料产品量 · kg"),t(f"{s['product_amount_kg']:,.2f}"),t(f"含氮 {s['product_n_fraction']:.0%}"),delta_color="off")
    cols[2].metric(t("总成本 · EUR"),t(f"{s['total_cost_eur']:,.2f}"),t(f"{s['cost_difference_eur']:+.2f} 较均匀"),delta_color="off")
    cols[3].metric(t("施氮率范围 · kg N/ha"),t(f"{s['minimum_rate']:.2f}–{s['maximum_rate']:.2f}"),t("243格计算 · 88格插值"),delta_color="off")
    label="演示情景" if result["manifest"]["input_mode"]=="demo" else "自定义输入"
    st.caption(t(f"当前结果：{label} / {'总量平衡' if s['budget_mode']=='equal_total' else '直接比例'} · N₀={s['n0_kg_n_ha']:g} kg N/ha · k={s['response_k']:g} · 上限±{s['maximum_adjustment']:.0%}。修改表单后点击“生成处方”更新。"))
    tabs=st.tabs([t(x) for x in ["处方地图","方案对照","明细与导出","数据与方法"]])
    with tabs[0]:map_view(result)
    with tabs[1]:comparisons_view(result)
    with tabs[2]:export_view(result,prepared)
    with tabs[3]:method_view(metadata,grid,result,config)


def main():
    """初始化界面状态，加载观测目录与网格数据，处理数据切换后的缓存失效，再根据左侧模块选择渲染对应页面。"""
    if st.session_state.get('workspace_version')!=2:
        old=st.session_state.get('result')
        if old is not None and 'input_draft' not in st.session_state:
            manifest=old['manifest'];parameters=manifest['parameters']
            keys=['response_k','maximum_adjustment','budget_mode','product_n_fraction','product_price_eur_kg','uniform_operation_eur_ha','variable_operation_eur_ha']
            st.session_state.input_draft=dict(input_mode=manifest['input_mode'],baseline_mode=manifest['baseline_mode'],
                budget=BudgetInputs(**manifest['budget_inputs']) if manifest['budget_inputs'] is not None else None,
                direct_n0=parameters['n0_kg_n_ha'],**{key:parameters[key] for key in keys})
        for key in ['result','reference','last_context','input_error']:st.session_state.pop(key,None)
        st.session_state.workspace_version=2
    catalog=load_catalog()
    with st.sidebar:
        st.button('Chinese' if language()=='en' else 'English',key='toggle_language',on_click=toggle_language,help=t('切换界面语言'))
        st.markdown(t('<div class="eyebrow">FIELDNOTE / M3M</div>'),unsafe_allow_html=True)
        st.markdown(t('## 冬大麦多光谱管理平台'))
        dataset_id=st.selectbox(t('观测数据'),[x['id'] for x in catalog],format_func=lambda value,locale=language():next(f"{season_t(x,locale)} · {x['growth_stage']}" for x in catalog if x['id']==value),key='dataset')
        page=st.radio(t('功能模块'),['多光谱影像','植被指数','长势分布','区域查询与统计','风险与管理建议','变量施氮'],key='workspace_page', format_func=label_formatter())
    metadata=next(x for x in catalog if x['id']==dataset_id)
    if st.session_state.get('active_dataset_id')!=dataset_id:
        for key in list(st.session_state):
            if key.startswith(('demo_','custom_')) or key in ('result','reference','last_context','input_draft'):
                del st.session_state[key]
        st.session_state.active_dataset_id=dataset_id
    try:
        grid,prepared,config,fingerprint=cached_dataset(metadata,project_path(metadata['grid_file']).stat().st_mtime_ns,project_path(metadata['scenario_file']).stat().st_mtime_ns)
    except (OSError,ValueError,KeyError) as exc:
        st.error(t(f'数据无法载入：{exc}'));st.info(t('运行 scripts/platform/prepare_platform_data.py 整理平台数据后重新载入。'));return
    if st.session_state.get('active_data_sha')!=fingerprint:
        for key in ['result','reference','last_context']:st.session_state.pop(key,None)
        st.session_state.active_data_sha=fingerprint
    st.markdown(f'<div class="eyebrow">{escape(t("多光谱可视化与作物管理"))}</div>',unsafe_allow_html=True)
    st.title(t(page))
    st.markdown(f'<span class="pill">{escape(season_t(metadata))}</span><span class="pill">{escape(t(metadata["crop"]))} {escape(metadata["growth_stage"])}</span><span class="pill">{escape(t("约20 m 网格"))}</span>',unsafe_allow_html=True)
    st.caption(t('本期长势与营养相关指标反映田内相对差异；管理建议是基于现有证据的核查计划，施氮量为未作田间响应标定的情景计算。'))
    if page in ('多光谱影像','植被指数','长势分布'):observation_page(metadata,grid,page)
    elif page=='区域查询与统计':region_page(metadata,grid)
    elif page=='风险与管理建议':management_page(metadata,grid,st.session_state.get('result'))
    else:prescription_page(metadata,grid,prepared,config,fingerprint)


main()

