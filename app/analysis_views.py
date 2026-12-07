"""Image, index, growth and management pages for the local platform."""
import json
from pathlib import Path
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import pydeck as pdk
import streamlit as st
from localization import label_formatter,t,language,data_t,frame_t
from grid_labels import (visual_grid_ids,visual_grid_frame,grid_label_formatter,clear_pending_review_notes,
                         RGB_MASK_REVIEW_SOURCE_IDS,review_note_for_display)
from m3m.platform import project_path,summarize_region
from m3m.visualization import GROWTH_COLORS,GROWTH_LABELS,load_layers,png_uri,scalar_png
from m3m.management import RULES,generate_management_report,management_markdown,management_table


@st.cache_data(show_spinner=False)
def cached_layers(metadata,mtime):
    """缓存影像预览图层；mtime 作为缓存键，源清单更新后会重新读取。"""
    return load_layers(metadata)


def choose_analysis_grid():
    """将地图点击的网格写入 Streamlit 会话状态，让侧栏详情与地图选择同步。"""
    objects=st.session_state.get('analysis_map',{}).get('selection',{}).get('objects',{}).get('analysis_grid',[])
    if objects:
        rid=objects[0].get('properties',{}).get('region_id')
        if rid is not None:st.session_state.grid_selection=int(rid)


def spatial_map(grid,content=None,bounds=None,risk=False,opacity=.95,show_grid=True,display_ids=None):
    """把可选栅格预览和网格矢量组合成交互地图；绘图前在 GeoJSON 副本中加入显示标签、提示内容和颜色，不改动源数据。"""
    layers=[]
    display_ids=display_ids or visual_grid_ids(grid)
    if content is not None:
        # Pydeck interprets ordinary non-HTTP strings as accessor expressions.
        # A data URI must remain a literal string for deck.gl's image loader.
        layers.append(pdk.Layer('BitmapLayer',id='raster_preview',image=pdk.types.String(png_uri(content)),bounds=bounds,opacity=opacity))
    data=json.loads(grid.to_json(drop_id=True,na='null'))
    for f in data['features']:
        p=f['properties'];p['visual_grid_id']=display_ids[int(p['region_id'])];p['ndre_text']=f"{p['ndre_median']:.4f}"
        p['risk_label']=t(p['risk_class'])
        p['growth_text']=f"{p['proxy_median_approx']:.2f}"
        p['risk_color']={0:[185,191,186,210],1:[164,202,174,210],2:[237,184,80,220],3:[190,65,60,230]}[p['risk_code']]
    layers.append(pdk.Layer('GeoJsonLayer',id='analysis_grid',data=data,filled=True,stroked=show_grid or risk,
                            get_fill_color='properties.risk_color' if risk else [0,0,0,1],
                            get_line_color=[255,255,255,145],line_width_min_pixels=.5,pickable=True,auto_highlight=True))
    bbox=grid.total_bounds
    chart=pdk.Deck(layers=layers,map_style=None,initial_view_state=pdk.ViewState(latitude=float((bbox[1]+bbox[3])/2),longitude=float((bbox[0]+bbox[2])/2),zoom=15.8),
                   tooltip={'text':t('网格 {visual_grid_id}\nNDRE中位数 {ndre_text}\n长势分数中位数 {growth_text}\n{risk_label}')})
    st.pydeck_chart(chart,height=600,on_select=choose_analysis_grid,key='analysis_map')
    st.caption(t('地图网格编号按原有顺序从1连续显示，原始数据编号保持不变。'))


def select_grid(grid):
    """验证当前选择仍属于数据集网格，再显示下拉选择并返回对应的一行网格记录。"""
    ids=grid.region_id.astype(int).tolist()
    display_ids=visual_grid_ids(grid)
    if st.session_state.get('grid_selection') not in ids:st.session_state.grid_selection=176 if 176 in ids else ids[0]
    rid=st.selectbox(t('查看网格'),ids,key='grid_selection',format_func=grid_label_formatter(display_ids))
    return grid.loc[grid.region_id==rid].iloc[0]


def legend(colors,labels):
    """按给定颜色和文字逐项绘制图例。"""
    for color,label in zip(colors,labels):
        st.markdown(t(f'<span style="display:inline-block;width:13px;height:13px;background:{color};margin-right:8px"></span>{label}'),unsafe_allow_html=True)


def observation_page(metadata,grid,section):
    """读取并选择多光谱、指数或长势图层，显示影像预览、原分辨率网格统计、地图交互和下载内容。"""
    try:manifest,arrays=cached_layers(metadata,project_path(metadata['raster_manifest']).stat().st_mtime_ns)
    except (OSError,ValueError,KeyError) as exc:
        st.error(t(f'影像预览无法载入：{exc}'))
        st.info(t('运行 scripts/platform/prepare_platform_layers.py 重新生成影像预览。'));return
    group={'多光谱影像':'multispectral','植被指数':'index','长势分布':'growth'}[section]
    choices=[x for x in manifest['layers'] if x['group']==group]
    identifier=st.selectbox(t('选择影像或图层'),[x['id'] for x in choices],index=next((i for i,x in enumerate(choices) if x['id']=='false_color'),0),format_func=lambda value,formatter=label_formatter():formatter(next(x['label'] for x in choices if x['id']==value)),key='layer_'+group)
    layer=next(x for x in choices if x['id']==identifier)
    if group=='multispectral':
        c1,c2,c3=st.columns(3)
        c1.metric(t('多光谱波段'),t('4 个'))
        c2.metric(t('原影像像元'),t('约5 cm'))
        c3.metric(t('预览尺寸'),t(f"{manifest['preview_width']} × {manifest['preview_height']}"))
        st.caption(t('Red、Green、NIR、RedEdge均来自多光谱正射；假彩色按标注的通道组合显示。RGB来自已配准的独立RGB正射。'))
        display_ids=visual_grid_ids(grid)
        candidate_labels=sorted(display_ids[rid] for rid in RGB_MASK_REVIEW_SOURCE_IDS if rid in display_ids)
        separator='、' if language()=='zh' else ', '
        candidate_label_text=separator.join(map(str,candidate_labels))
        st.info(t('RGB掩膜核查对象为网页显示编号{ids}。这些是NDRE相对排名双侧极端网格；对RGB中可见的疑似非冠层区域进行人工标注，排除标注像元后重算NDRE，用于检验候选格对影像组成是否敏感；此项核查不判定痕迹成因。').format(ids=candidate_label_text))
        content=project_path(layer['png']).read_bytes()
    elif group=='index':
        stats=layer['statistics'];cols=st.columns(4)
        for col,label,value in zip(cols,['均值','中位数估计','标准差','共同有效像元'],[f"{stats['mean']:.4f}",f"{stats['median_histogram_estimate']:.4f}",f"{stats['stddev']:.4f}",f"{int(stats['valid_pixels']):,}"]):col.metric(t(label),value)
        st.caption(t('统计来自原始分辨率分析成果；中位数由10万箱直方图估计。下方颜色范围仅改变显示，不改变指数和统计。'))
        defaults={'ndvi':(.2,.95),'ndre':(.1,.45),'evi2':(.1,.8)}[identifier]
        lo=float(np.floor(stats['minimum']*1000)/1000);hi=float(np.ceil(stats['maximum']*1000)/1000)
        limits=st.slider(t('颜色显示范围'),lo,hi,defaults,.001,key='limits_'+identifier)
        content=scalar_png(arrays[identifier],*limits)
        st.latex({'ndvi':r'NDVI=(NIR-Red)/(NIR+Red)','ndre':r'NDRE=(NIR-RedEdge)/(NIR+RedEdge)','evi2':r'EVI2=2.5(NIR-Red)/(NIR+2.4Red+1)'}[identifier])
    else:
        stats=manifest['growth_statistics'];cols=st.columns(3)
        cols[0].metric(t('全田平均代理分数'),t(f"{stats['mean_score_0_100']:.2f} / 100"))
        cols[1].metric(t('代理分数标准差'),t(f"{stats['stddev_score']:.2f}"))
        cols[2].metric(t('共同有效像元'),t(f"{int(stats['valid_pixels']):,}"))
        st.latex(r'S=50\,rank(EVI2)+50\,rank(NDRE)')
        st.caption(t('长势计算采用EVI2+NDRE等权方案，rank为本田有效像元的百分位秩。连续分数与五级区划均读取既有成果；五级图没有在预览上重新分级。'))
        content=scalar_png(arrays[identifier],0,100,categorical=identifier=='growth_class')
        limits=(0,100)
    a,b=st.columns([2.2,1],gap='large')
    with a:
        controls=st.columns(2)
        opacity=controls[0].slider(t('影像透明度'),0.,1.,.95,.01,key='raster_opacity')
        show_grid=controls[1].checkbox(t('显示20 m网格'),value=False,key='raster_grid')
        spatial_map(grid,content,manifest['bounds_wgs84'],opacity=opacity,show_grid=show_grid)
        st.caption(t('拖动、缩放并点击田内网格查看对应统计。显示图为降采样预览；原始影像与科学结果保留在项目成果目录。'))
    with b:
        row=select_grid(grid)
        st.markdown(t('### 网格统计'))
        if group=='index':
            value=getattr(row,identifier+'_median')
            st.metric(t(identifier.upper()+'中位数'),t(f'{value:.4f}'))
            st.caption(t('此处是原20 m网格统计，不是当前预览像元的读数。'))
        elif group=='growth':
            st.metric(t('长势代理中位数'),t(f'{row.proxy_median_approx:.2f} / 100'))
            level=int(np.searchsorted(manifest['growth_grid_thresholds'],row.proxy_median_approx,side='left'))
            st.write(t(f'网格中位数对应：**{GROWTH_LABELS[level]}**'))
            st.caption(t('使用原全田分数的分位阈值解释网格中位数。'))
        else:st.write(t(f'原风险：**{row.risk_class}**'))
        st.write(t(f'田内面积：{row.field_area_m2:.2f} m²  \n影像有效覆盖：{row.coverage_fraction:.1%}'))
        if not row.eligible:st.info(t('覆盖不足80%，网格统计仅作描述；风险未分级。'))
        review_note=review_note_for_display(row.review_note)
        if review_note:st.caption(t(review_note))
        st.markdown(t('### 显示说明'))
        if identifier=='growth_class':legend(GROWTH_COLORS,GROWTH_LABELS)
        elif group in ('index','growth'):
            legend(['#ae4a32','#f2e9b4','#206c4a'],['较低显示值','中间显示值','较高显示值'])
            st.caption(t(f'显示范围：{limits[0]:.3f}—{limits[1]:.3f}'))
        elif layer['kind']=='grayscale':st.caption(t(f"2%—98%拉伸：{layer['stretch'][0]:.4f}—{layer['stretch'][1]:.4f}，属于近似反射率的显示强度。"))
        else:st.caption(t(layer.get('registration','各通道分别按预览有效值2%—98%拉伸。')))
    if group=='growth':
        st.markdown(t('### 原分辨率五级面积'))
        area=pd.DataFrame(manifest['growth_class_areas'])[['class_code','area_ha','area_percent']]
        area['相对等级']=[GROWTH_LABELS[int(x)-1] for x in area.class_code]
        st.dataframe(frame_t(area[['相对等级','area_ha','area_percent']].rename(columns={'area_ha':'面积 ha','area_percent':'占比 %'})),hide_index=True,width='stretch')
        st.caption(t('面积接近各20%由分位分级规则决定，不能解释为相同比例的健康或受胁迫作物。'))
    if group in ('index','growth') and identifier!='growth_class':
        with st.expander(t('查看预览值分布')):
            values=arrays[identifier];values=values[np.isfinite(values)]
            count,edges=np.histogram(values,bins=50)
            fig=go.Figure(go.Bar(x=(edges[:-1]+edges[1:])/2,y=count,marker_color='#397a5b'))
            fig.update_layout(height=260,xaxis_title=t(layer['label']),yaxis_title=t('预览样本频数'),margin=dict(l=10,r=10,t=10,b=10))
            st.plotly_chart(fig,width='stretch')
    with st.expander(t('二维预览、下载与源文件')):
        st.image(content,width=400)
        st.download_button(t('下载当前显示预览'),content,identifier+'_preview.png','image/png',on_click='ignore')
        st.write(t('源文件：')+Path(layer['source'].replace('\\','/')).name)
        st.caption(t(f"原始网格：{layer['source_width']} × {layer['source_height']}；{layer['source_crs']}。")+' '+t(manifest['note']))
    if group=='multispectral':st.caption(t('Green存在前期白板饱和问题，因此允许查看Green影像，但正式植被指数沿用NDVI、NDRE和EVI2，不纳入GNDVI。'))


def management_page(metadata,grid,result):
    """根据当前网格证据和处方结果生成管理报告，展示单格计划、依据与建议，并提供全田表格和文件导出。"""
    try:layers,_=cached_layers(metadata,project_path(metadata['raster_manifest']).stat().st_mtime_ns)
    except (OSError,ValueError,KeyError) as exc:st.error(t(f'长势资料无法载入：{exc}'));return
    report=data_t(generate_management_report(grid,metadata,layers,result))
    st.caption(t('本页把影像与长势结果转成田间巡查、对照采样和施肥记录核对计划；逐格施氮调整量按当前处方情景计算。'))
    cols=st.columns(3)
    cols[0].metric(t('优先田间巡查'),t(str(report['priority_counts']['1'])+' 格'))
    cols[1].metric(t('重点区域对照'),t(str(report['priority_counts']['2'])+' 格'))
    cols[2].metric(t('纳入计划网格'),t(str(report['grid_count'])+' 格'))
    source_ids=grid.region_id.astype(int).tolist()
    if st.session_state.get('grid_selection') not in source_ids:
        st.session_state.grid_selection=176 if 176 in source_ids else source_ids[0]
    selected_source_id=int(st.session_state.grid_selection)
    selected_item=next(x for x in report['items'] if x['grid_id']==selected_source_id)
    selected_display_id=visual_grid_ids(grid)[selected_source_id]
    st.markdown(t('### 田块管理计划'))
    st.caption(t(f"当前选择：网格{selected_display_id} · 优先级{selected_item['priority']}"))
    st.write(t(selected_item['management_plan']))
    a,b=st.columns([1.7,1.2],gap='large')
    with a:
        spatial_map(grid,risk=True)
        st.caption(t('原风险分区：红为较高、黄为中等、青为常规、灰为覆盖不足；风险类别沿用既有分区结果。'))
    with b:
        row=select_grid(grid)
        item=next(x for x in report['items'] if x['grid_id']==int(row.region_id))
        display_id=visual_grid_ids(grid)[int(row.region_id)]
        st.markdown(t(f"### {item['title']}"))
        st.write(t(f"**网格{display_id} · 优先级{item['priority']}**"))
        st.markdown(t('**依据**'))
        for evidence in item['evidence']:st.write(t('• '+evidence))
        st.markdown(t('**建议**'))
        if item['scenario_action']:
            st.write(t(item['scenario_action']))
        else:
            st.caption(t('尚未生成处方情景；完成处方计算后，这里会显示本格施氮调整量和格内用量。'))
    st.markdown(t('### 全田建议清单与导出'))
    st.dataframe(frame_t(visual_grid_frame(management_table(report),visual_grid_ids(grid))),hide_index=True,width='stretch',height=300)
    c1,c2,c3=st.columns(3)
    c1.download_button(t('下载管理建议 CSV'),frame_t(management_table(report)).to_csv(index=False).encode('utf-8-sig'),'management_advice.csv','text/csv',on_click='ignore',width='stretch')
    c2.download_button(t('下载管理建议 JSON'),json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False).encode('utf-8'),'management_advice.json','application/json',on_click='ignore',width='stretch')
    c3.download_button(t('下载管理建议说明'),t(management_markdown(report)).encode('utf-8'),'management_advice.md','text/markdown',on_click='ignore',width='stretch')
    with st.expander(t('建议规则与解释范围')):
        st.dataframe(frame_t(pd.DataFrame([{'规则':key,'触发条件':value[0],'行动':value[1]} for key,value in RULES.items()])),hide_index=True,width='stretch')
        st.write(t(report['interpretation']))


def region_page(metadata,grid):
    """按风险等级、用户选择和覆盖率筛选网格；再按实际田内面积汇总，并把普通网格与专项敏感性网格分表展示。"""
    st.caption(t('按原风险等级查询区域，或选择一个及多个网格；面积按田块边界内的实际几何计算。'))
    kind=st.radio(t('查询方式'),['全田','按风险等级','自选网格'],horizontal=True,key='query_kind', format_func=label_formatter())
    selected=grid
    if kind=='按风险等级':
        classes=st.multiselect(t('风险等级'),list(dict.fromkeys(grid.risk_class)),default=['较高相对风险区'],key='query_risk',format_func=label_formatter())
        selected=grid[grid.risk_class.isin(classes)]
    elif kind=='自选网格':
        display_ids=visual_grid_ids(grid)
        ids=st.multiselect(t('网格编号，可输入编号搜索'),grid.region_id.astype(int).tolist(),default=[176,212,241],key='query_ids',format_func=grid_label_formatter(display_ids))
        selected=grid[grid.region_id.isin(ids)]
    if st.checkbox(t('仅保留有效覆盖不少于80%的网格'),key='query_eligible'):
        selected=selected[selected.eligible]
    if len(selected)==0:st.info(t('当前没有匹配网格，请调整查询条件。'));return
    summary=summarize_region(selected)
    c1,c2,c3=st.columns(3)
    c1.metric(t('选中区域'),t(str(summary['grid_count'])+' 格'))
    c2.metric(t('田内面积'),t(f"{summary['area_ha']:.4f} ha"))
    c3.metric(t('原合格网格'),t(str(summary['eligible_count'])+' 格'))
    a,b=st.columns([1.7,1.1])
    with a:spatial_map(selected,risk=True,display_ids=visual_grid_ids(grid))
    with b:
        st.markdown(t('### 区域统计'))
        st.dataframe(frame_t(pd.DataFrame({'统计项':['NDVI网格中位数加权均值','NDRE网格中位数加权均值','EVI2网格中位数加权均值','长势分数网格均值的加权均值'],
                                   '结果':[summary['area_weighted_ndvi_grid_median'],summary['area_weighted_ndre_grid_median'],summary['area_weighted_evi2_grid_median'],summary['area_weighted_proxy_mean']]})),hide_index=True,width='stretch')
        st.caption(t(summary['definition']))
        st.caption(t('覆盖不足格的指数与长势统计仅作描述；可勾选覆盖筛选后再比较。'))
        risk=selected.groupby('risk_class').field_area_m2.sum().reset_index()
        risk['area_ha']=risk.field_area_m2/10000
        st.dataframe(frame_t(risk[['risk_class','area_ha']].rename(columns={'risk_class':'原风险等级','area_ha':'田内面积 ha'})),hide_index=True,width='stretch')
    sensitivity_columns=[
        'edge5_percentile','edge5_retained_fraction','mask_base_percentile',
        'mask_min_percentile','mask_max_percentile',
        'mask_tail_retained_settings','mask_settings',
    ]
    selected_ids=selected.region_id.astype(int)
    is_sensitivity_grid=selected_ids.isin(RGB_MASK_REVIEW_SOURCE_IDS)
    general=selected.loc[~is_sensitivity_grid].drop(columns='geometry').drop(
        columns=sensitivity_columns+['is_relative_high_reference'],errors='ignore')
    special=selected.loc[is_sensitivity_grid].drop(columns='geometry')
    special_order=['region_id','is_relative_high_reference']
    special=special[[*special_order,*[column for column in special.columns if column not in special_order]]]
    labels=visual_grid_ids(grid)

    st.markdown(t('### 普通网格数据'))
    st.caption(t('普通网格表不显示边缘排除和人工掩膜敏感性字段；这些专项字段仅在下方专项表展示。'))
    if len(general):
        general=clear_pending_review_notes(general)
        st.dataframe(frame_t(visual_grid_frame(general,labels)),hide_index=True,width='stretch',height=280)
    else:
        st.info(t('当前筛选中没有其他普通网格。'))

    st.markdown(t('### 极端网格专项敏感性结果'))
    if len(special):
        special_display_ids=sorted(labels[int(rid)] for rid in special.region_id)
        st.caption(t('专项敏感性分析只针对预先选定的7个极端网格（4个相对高端参照格和3个低端候选格）；其余网格未做该项检查。本次查询显示：{grid_ids}。').format(grid_ids='、'.join(map(str,special_display_ids))))
        st.dataframe(frame_t(visual_grid_frame(special,labels)),hide_index=True,width='stretch',height=280)
    else:
        st.info(t('当前筛选中未包含这7个专项核查网格。'))

    c1,c2,c3,c4=st.columns(4)
    c1.download_button(t('下载普通网格 CSV'),frame_t(general).to_csv(index=False).encode('utf-8-sig'),'general_grid_data.csv','text/csv',on_click='ignore',width='stretch')
    c2.download_button(t('下载7格敏感性 CSV'),frame_t(special).to_csv(index=False).encode('utf-8-sig'),'extreme_grid_sensitivity.csv','text/csv',on_click='ignore',width='stretch',disabled=special.empty)
    c3.download_button(t('下载查询区域 GeoJSON'),frame_t(selected,columns=False).to_json(drop_id=True,na='null').encode('utf-8'),'region_query.geojson','application/geo+json',on_click='ignore',width='stretch')
    c4.download_button(t('下载区域统计 JSON'),json.dumps(data_t(summary),ensure_ascii=False,indent=2,allow_nan=False).encode('utf-8'),'region_summary.json','application/json',on_click='ignore',width='stretch')
