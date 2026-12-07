"""Overlay the original field boundary with official LBGR soil maps.

Run with the project's geospatial Python environment. Downloads are bounded to
the field plus a 100 m margin. Categorical cells are never interpolated. This
audit does not estimate field-measured Nmin or prescribe nitrogen rates.
"""
from pathlib import Path
from datetime import datetime, timezone
import io
import json
import math
import hashlib
import requests
import numpy as np
import pandas as pd
import geopandas as gpd
import rasterio
from rasterio.features import shapes
from shapely.geometry import shape
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import Patch

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'outputs/soil_audit'
BOUNDARY = ROOT.parent / 'M3M_WinterBarley_Dataset/M3M_WinterBarley_Dataset/boundary.gpkg'
KBK = 'https://inspire.brandenburg.de/services/kbk_wcs'
WFS = 'https://inspire.brandenburg.de/services/boartsubstr_wfs'
LEGEND = {
    0: ('Reinsand', '砂土'),
    1: ('Reinsand ueber Lehmsand', '砂土覆于壤质砂土'),
    11: ('Lehmsand', '壤质砂土'),
    12: ('Lehmsand ueber Lehm', '壤质砂土覆于壤土'),
    13: ('Lehmsand ueber Schluff', '壤质砂土覆于粉土'),
    22: ('Lehm', '壤土'),
}


def main():
    """读取田块边界，查询并叠加官方土壤图层，汇总田块内土壤单元及面积占比。"""
    for d in ['sources', 'tables', 'vectors', 'rasters', 'figures']:
        (OUT / d).mkdir(parents=True, exist_ok=True)
    field_gdf = gpd.read_file(BOUNDARY).to_crs(25833)
    field = field_gdf.geometry.union_all()
    bounds = field.bounds
    # Match native 10 m cell edges exactly; keep native CRS and resolution.
    xmin, ymin = [math.floor((v-100)/10)*10 for v in bounds[:2]]
    xmax, ymax = [math.ceil((v+100)/10)*10 for v in bounds[2:]]
    requests_log = []

    def fetch(url, params, name):
        """向官方土壤图层服务请求研究区及缓冲范围内的土壤要素，并保存返回的空间记录。"""
        r = requests.get(url, params=params, timeout=60)
        r.raise_for_status()
        (OUT / 'sources' / name).write_bytes(r.content)
        requests_log.append({'file': name, 'url': r.url,
                             'sha256': hashlib.sha256(r.content).hexdigest()})
        return r.content

    fetch(KBK, {'service':'WCS','request':'GetCapabilities'}, 'kbk_capabilities.xml')
    fetch(KBK, {'service':'WCS','version':'2.0.1','request':'DescribeCoverage',
                'coverageId':'bft'}, 'bft_description.xml')
    params = [('service','WCS'),('version','2.0.1'),('request','GetCoverage'),
              ('coverageId','bft'),('format','image/tiff'),
              ('subset',f'x({xmin},{xmax})'),('subset',f'y({ymin},{ymax})'),
              ('interpolation','NEAREST')]
    raw = fetch(KBK, params, 'kbk_bft_native_10m.tif')
    (OUT / 'rasters/kbk_bft_native_10m.tif').write_bytes(raw)
    with rasterio.open(OUT / 'rasters/kbk_bft_native_10m.tif') as src:
        arr = src.read(1)
        if src.crs.to_epsg() != 25833 or not np.allclose(src.res, [10, 10]):
            raise ValueError(f'Unexpected grid: {src.crs}, {src.res}')
        good = src.read_masks(1) > 0
        if not np.all(arr[good] == np.round(arr[good])):
            raise ValueError('Non-integer categorical values')
        records = []
        for geom, value in shapes(arr.astype('int32'), mask=good, transform=src.transform):
            clipped = shape(geom).intersection(field)
            if clipped.area > 1e-8:
                code = int(value)
                de, zh = LEGEND.get(code, (f'code {code}', f'类别{code}'))
                records.append({'bft_code':code, 'label_de':de, 'label_zh':zh,
                                'geometry':clipped})
        native_res = list(src.res)
    bft = gpd.GeoDataFrame(records, crs=25833).dissolve(
        by=['bft_code','label_de','label_zh'], as_index=False)
    bft['area_m2'] = bft.area
    bft['percent_field'] = bft.area / field.area * 100

    soil_raw = fetch(WFS, {'service':'WFS','version':'2.0.0','request':'GetFeature',
                          'typeNames':'app:bodenarten','srsName':'EPSG:25833',
                          'bbox':f'{xmin},{ymin},{xmax},{ymax},EPSG:25833',
                          'outputFormat':'application/geo+json'}, 'topsoil_wfs.geojson')
    # The service serializes GeoJSON as WGS84 even when EPSG:25833 is requested.
    soil = gpd.read_file(io.BytesIO(soil_raw)).to_crs(25833)
    soil['geometry'] = soil.geometry.intersection(field)
    soil = soil[soil.area > 1e-8].copy()
    soil['area_m2'] = soil.area
    soil['percent_field'] = soil.area / field.area * 100
    soil['vdlufa_group'] = soil.vdlufa_art.str.extract(r'(\d+)')[0].astype(int)
    soil['lelf_broad_group'] = soil.vdlufa_group.map({1:'light',2:'light',3:'medium',4:'heavy',5:'heavy'})

    for ident, name in [('77984c2d-23b6-4e5b-b47a-a2632e4a05be','topsoil_metadata.xml'),
                        ('16ca9ed3-bc9e-42ef-8b79-1bd878251f84','bft_metadata.xml')]:
        fetch('https://geoportal.brandenburg.de/gs-json/xml', {'fileid':ident}, name)
    fetch('https://isk.geobasis-bb.de/geodienste/lbgr/KBK_Erlaeuterungen.pdf',
          None, 'KBK_Erlaeuterungen.pdf')
    fetch('https://lelf.brandenburg.de/sixcms/media.php/9/Richtwerte-Nmin-2024.pdf',
          None, 'Richtwerte-Nmin-2024.pdf')

    for a, name in [(bft,'kbk_bft_field'),(soil,'topsoil_vdlufa_field')]:
        a.to_file(OUT / 'vectors' / f'{name}.gpkg', driver='GPKG')
        a.drop(columns='geometry').to_csv(OUT/'tables'/f'{name}.csv', index=False, encoding='utf-8-sig')
        covered = a.geometry.union_all().area
        if not np.isclose(covered,field.area,atol=.01):
            raise ValueError(f'{name}: incomplete field coverage {covered} vs {field.area}')
    grids = gpd.read_file(ROOT/'outputs/risk_zoning/vectors/risk_zones_20m.geojson').to_crs(25833)
    memberships = []
    for r in grids.itertuples():
        for layer, code_col in [(bft,'bft_code'),(soil,'vdlufa_group')]:
            parts={}
            for s in layer.itertuples():
                area = r.geometry.intersection(s.geometry).area
                if area > 1e-8:
                    key = int(getattr(s,code_col))
                    parts[key] = parts.get(key,0) + area
            for code,area in parts.items():
                memberships.append({'region_id':int(r.region_id),'risk_class':r.risk_class,
                    'soil_layer':code_col,'soil_code':code,'overlap_m2':area,
                    'percent_grid_polygon':area/r.geometry.area*100})
    pd.DataFrame(memberships).to_csv(OUT/'tables/grid_soil_overlaps.csv',index=False,encoding='utf-8-sig')
    summary = {
        'retrieved_utc':datetime.now(timezone.utc).isoformat(),
        'boundary_source':str(BOUNDARY), 'analysis_crs':'EPSG:25833',
        'field_area_m2':field.area,'kbk_resolution_m':native_res,
        'bft_classes':bft.drop(columns='geometry').to_dict('records'),
        'vdlufa_groups':soil.groupby('vdlufa_group').area_m2.sum().to_dict(),
        'lelf_broad_groups':soil.groupby('lelf_broad_group').area_m2.sum().to_dict(),
        'area_method':'Exact polygon intersection with field; KBK native cells polygonized, no centre-only sampling.',
        'interpretation':'Map membership only. Topsoil WFS is 1:300000 generalized soil associations; boundary slivers do not prove local differences. KBK units are KA soil-profile texture combinations, not VDLUFA group IDs.',
        'nitrogen':'No Nmin measurement or spatial nitrogen demand inferred. LELF 2024 requires matching crop, previous crop and broad soil group.',
        'sources':requests_log,
    }
    (OUT/'soil_audit_summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')

    plt.rcParams.update({'font.sans-serif':['Microsoft YaHei'],'axes.unicode_minus':False})
    fig, axes = plt.subplots(1,2,figsize=(10,8.2))
    colors={0:'#f4e8a4',1:'#f6c97a',11:'#bf8e50',12:'#b4724a',13:'#965b56',22:'#795b43'}
    group_colors={1:'#ecdba0',2:'#9ab878',3:'#e0a970',4:'#8db4cb',5:'#ad8ac1'}
    soil.plot(ax=axes[0],color=[group_colors[int(x)] for x in soil.vdlufa_group],edgecolor='#6a6a6a',linewidth=.65)
    bft.plot(ax=axes[1],color=[colors.get(int(x),'#999999') for x in bft.bft_code],edgecolor='none')
    field_gdf.boundary.plot(ax=axes[0],color='#222222',linewidth=.8)
    field_gdf.boundary.plot(ax=axes[1],color='#222222',linewidth=.8)
    for ax in axes:
        for rid in [176,212,241]:
            p=grids.loc[grids.region_id==rid].geometry.iloc[0].representative_point()
            ax.plot(p.x,p.y,'o',ms=3,color='#bb2727')
            ax.annotate(str(rid),(p.x,p.y),xytext=(4,0),textcoords='offset points',fontsize=8,color='#8d1616')
        ax.set_aspect('equal');ax.set_xlim(bounds[0]-60,bounds[2]+90);ax.set_ylim(bounds[1]-20,bounds[3]+30)
        ax.ticklabel_format(style='plain',useOffset=False);ax.tick_params(labelsize=8)
        ax.set_xlabel('东坐标 / m（EPSG:25833）',fontsize=9)
        ax.set_ylabel('北坐标 / m',fontsize=9)
        x,y=bounds[0]+20,bounds[1]+45
        ax.plot([x,x+100],[y,y],color='black',lw=2);ax.text(x+50,y+8,'100 m',ha='center',fontsize=8)
    handles=[]
    for code,g in soil.groupby('vdlufa_group'):
        pct=g.area.sum()/field.area*100
        handles.append(Patch(facecolor=group_colors[code],label=f'VDLUFA组{code}：{pct:.3f}%'))
    axes[0].legend(handles=handles,loc='lower left',bbox_to_anchor=(0,-.19),frameon=False,fontsize=9)
    axes[1].legend(handles=[Patch(facecolor=colors.get(int(r.bft_code),'#999999'),label=f'{r.bft_code} {r.label_zh}：'+(f'{r.percent_field:.2f}%' if r.percent_field>=.01 else '<0.01%')) for r in bft.itertuples()],loc='lower left',bbox_to_anchor=(0,-.24),frameon=False,fontsize=8)
    axes[0].set_title('表土VDLUFA组（概化比例尺1:300,000）',fontsize=10)
    axes[1].set_title('KBK土层质地组合（原生10 m）',fontsize=10)
    fig.suptitle('田块土壤类别核查：两个图层的类别代码含义不同',fontsize=13,y=.98)
    fig.text(.5,.035,'来源：© LBGR Brandenburg，表土图 dl-de/by-2-0；边界为项目原始 boundary.gpkg。\n红点为3个原低端候选格；该图不表示实测Nmin或施肥率。',ha='center',fontsize=8)
    fig.subplots_adjust(left=.09,right=.98,bottom=.24,top=.91,wspace=.3)
    fig.savefig(OUT/'figures/field_soil_comparison.png',dpi=200)
    plt.close(fig)
    print(json.dumps({k:summary[k] for k in ['field_area_m2','bft_classes','vdlufa_groups','lelf_broad_groups']},ensure_ascii=True,indent=2))


if __name__=='__main__':
    main()
