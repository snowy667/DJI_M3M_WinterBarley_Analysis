"""Check 2023 crop declarations overlapping the project's 2024 barley field.

Source: European Commission JRC EuroCropsV2, de4_2023.parquet. The output
describes declared main crops, not verified harvest/rotation or fertilizer use.
"""
from pathlib import Path
from datetime import datetime, timezone
import hashlib
import json
import requests
import numpy as np
import pandas as pd
import geopandas as gpd
import pyarrow.parquet as pq
from shapely import from_wkb
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import Patch

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'outputs/crop_history_audit'
BOUNDARY = ROOT.parent/'M3M_WinterBarley_Dataset/M3M_WinterBarley_Dataset/boundary.gpkg'
URL = 'https://jeodpp.jrc.ec.europa.eu/ftp/jrc-opendata/DRLL/EuroCropsV2/gpqt/de4_2023.parquet'


def main():
    """读取田块边界和上一年度作物申报数据，筛选相交记录并统计重叠面积与作物类型。"""
    for d in ['sources','tables','vectors','figures']:
        (OUT/d).mkdir(parents=True,exist_ok=True)
    path=OUT/'sources/de4_2023.parquet'
    if not path.exists():
        r=requests.get(URL,stream=True,timeout=(30,60))
        r.raise_for_status()
        part=path.with_suffix('.partial')
        with part.open('wb') as f:
            for chunk in r.iter_content(2**20):
                f.write(chunk)
        part.replace(path)
    pf=pq.ParquetFile(path)
    print(pf.schema,flush=True)
    print('metadata',str(pf.schema_arrow.metadata)[:5000],flush=True)
    data=pd.read_parquet(path)
    geom_col='geom' if 'geom' in data else 'geometry'
    field_gdf=gpd.read_file(BOUNDARY).to_crs(3035)
    field=field_gdf.geometry.union_all()
    a=gpd.GeoDataFrame(data.drop(columns=geom_col),geometry=from_wkb(data[geom_col]),crs=3035)
    idx=a.sindex.query(field,predicate='intersects')
    matched=a.iloc[idx].copy()
    matched['overlap_m2']=matched.geometry.intersection(field).area
    matched=matched[matched.overlap_m2>.01].copy()
    matched['percent_field']=matched.overlap_m2/field.area*100
    matched.drop(columns='geometry').to_csv(OUT/'tables/crop_2023_field_matches.csv',index=False,encoding='utf-8-sig')
    matched.to_file(OUT/'vectors/crop_2023_matching_parcels.gpkg',driver='GPKG')
    clipped=matched.copy()
    clipped['geometry']=clipped.geometry.intersection(field)
    clipped.to_file(OUT/'vectors/crop_2023_field_clipped.gpkg',driver='GPKG')
    summary={'retrieved_utc':datetime.now(timezone.utc).isoformat(),'source_url':URL,
             'source_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
             'source_year':2023,'source_crs':'EPSG:3035','boundary_source':str(BOUNDARY),
             'field_area_m2':field.area,
             'matched_crop_codes':matched.drop(columns='geometry').to_dict('records'),
             'covered_m2':clipped.geometry.union_all().area,
             'interpretation':'2023 declared main crop overlap only; actual preceding crop still requires correct crop-code mapping and temporal interpretation.'}
    (OUT/'crop_history_summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
    print(matched.drop(columns='geometry').to_json(orient='records',force_ascii=True),flush=True)
    print('field coverage percent',summary['covered_m2']/field.area*100,flush=True)
    # Archive the authors' crop-code mapping and source documentation.
    for name,url in [
        ('eurocrops_v2_mapping.csv','https://raw.githubusercontent.com/Martincccc/EuroCropsV2/main/data/cropcodemapping/eurocrops.csv'),
        ('EuroCropsV2_README.md','https://raw.githubusercontent.com/Martincccc/EuroCropsV2/main/README.md')]:
        r=requests.get(url,timeout=40)
        if r.ok:(OUT/'sources'/name).write_bytes(r.content)
    mapping=pd.read_csv(OUT/'sources/eurocrops_v2_mapping.csv',dtype=str)
    mapping=mapping[mapping.nuts=='de4']
    if mapping.original_code.duplicated().any():
        raise ValueError('Ambiguous crop codes in source mapping')
    interpreted=matched.merge(mapping,on='original_code',how='left',validate='many_to_one')
    interpreted.drop(columns='geometry').to_csv(OUT/'tables/crop_2023_field_matches.csv',index=False,encoding='utf-8-sig')
    summary['matched_crop_codes']=interpreted.drop(columns='geometry').to_dict('records')
    summary['mapping_url']='https://github.com/Martincccc/EuroCropsV2/blob/main/data/cropcodemapping/eurocrops.csv'
    summary['mapping_sha256']=hashlib.sha256((OUT/'sources/eurocrops_v2_mapping.csv').read_bytes()).hexdigest()
    summary['uncovered_m2']=field.difference(clipped.geometry.union_all()).area
    summary['covered_percent']=summary['covered_m2']/field.area*100
    summary['interpretation']='2023 declared main crop inferred as preceding main crop for 2024 winter barley. No farm rotation/harvest records or intermediate-crop verification. Unmatched area retained as unknown.'
    (OUT/'crop_history_summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
    # Use local UTM for the figure; coverage statistics above are equal-area CRS.
    local_field=field_gdf.to_crs(25833)
    local_match=interpreted.to_crs(25833)
    field_local=local_field.geometry.union_all()
    overlap=local_match.geometry.union_all().intersection(field_local)
    gap=field_local.difference(overlap)
    plt.rcParams.update({'font.sans-serif':['Microsoft YaHei'],'axes.unicode_minus':False})
    fig,ax=plt.subplots(figsize=(7.5,8.5))
    local_match.plot(ax=ax,color='#ddebd6',edgecolor='#9aad8e',linewidth=.7)
    gpd.GeoSeries([overlap],crs=25833).plot(ax=ax,color='#83b77b',edgecolor='none')
    if not gap.is_empty:gpd.GeoSeries([gap],crs=25833).plot(ax=ax,color='#edb44f',edgecolor='none')
    local_field.boundary.plot(ax=ax,color='#222222',linewidth=1)
    xmin,ymin,xmax,ymax=field_local.bounds
    ax.set_xlim(xmin-50,xmax+65);ax.set_ylim(ymin-30,ymax+30);ax.set_aspect('equal')
    ax.ticklabel_format(style='plain',useOffset=False);ax.tick_params(labelsize=9)
    ax.set_xlabel('东坐标 / m（EPSG:25833）');ax.set_ylabel('北坐标 / m')
    ax.set_title('2023年主作物申报记录与研究田块匹配',fontsize=14,pad=15)
    ax.legend(handles=[Patch(facecolor='#83b77b',label=f'研究田块内：青贮玉米（411），{summary["covered_percent"]:.2f}%'),
        Patch(facecolor='#edb44f',label=f'未匹配到记录：{100-summary["covered_percent"]:.2f}%'),
        Patch(facecolor='#ddebd6',label='2023年申报地块在田界外的部分'),
        Patch(facecolor='none',edgecolor='#222222',label='项目原始田块边界')],loc='lower left',bbox_to_anchor=(0,-.235),frameon=False,fontsize=9)
    ax.plot([xmin+10,xmin+110],[ymin+45,ymin+45],color='black',lw=2)
    ax.text(xmin+60,ymin+53,'100 m',ha='center',fontsize=9)
    fig.text(.5,.025,'来源：European Commission JRC，EuroCrops v2.0，de4_2023；代码由作者映射表解释。\n覆盖率按EPSG:3035等积投影计算；2023年申报主作物不等于农场轮作实测记录。',ha='center',fontsize=8)
    fig.subplots_adjust(left=.15,right=.97,top=.92,bottom=.24)
    fig.savefig(OUT/'figures/previous_crop_2023_overlap.png',dpi=180)
    plt.close(fig)


if __name__=='__main__':
    main()
