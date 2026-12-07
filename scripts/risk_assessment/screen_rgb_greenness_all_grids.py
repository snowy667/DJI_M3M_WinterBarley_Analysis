"""Screen all field grids for low RGB greenness as a review cue.

This is an RGB colour screen, not a soil/track classifier and not manual review.
It never edits source rasters, grid IDs, NDRE values, or risk classes.
"""
from pathlib import Path
import json

import geopandas as gpd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import rasterio
from rasterio.enums import Resampling
from rasterio.vrt import WarpedVRT
from rasterio.windows import Window

ROOT=Path(__file__).resolve().parents[2]
RGB=ROOT/'outputs/rgb_interference/rasters/rgb_registered_5cm.tif'
NDRE=ROOT/'outputs/indices/winterbarley_ndre.tif'
COMMON=ROOT/'outputs/nitrogen_risk/rasters/ndre_signed_rank_deviation.tif'
GRID=ROOT/'outputs/nitrogen_risk/tables/nitrogen_region_statistics.csv'
ANNOTATIONS=ROOT/'outputs/rgb_interference/rgb_manual_annotations.json'
MANUAL_RESULTS=ROOT/'outputs/rgb_interference/tables/manual_background_sensitivity.csv'
ZONES=ROOT/'outputs/risk_zoning/vectors/risk_zones_20m.geojson'
OUT=ROOT/'outputs/rgb_interference/all_grid_rgb_screen'
THRESHOLDS=(.02,.05,.08)
SCREEN_THRESHOLD=.05


def main():
    """逐网格汇总RGB绿色像元比例作为人工复核线索；该筛查不直接分类裸土、车辙或营养状态。"""
    OUT.mkdir(parents=True,exist_ok=True)
    grids=pd.read_csv(GRID)
    manual_ids={int(value) for value in json.loads(ANNOTATIONS.read_text(encoding='utf-8'))}
    records=[]
    with rasterio.open(NDRE) as ndre,rasterio.open(COMMON) as common,rasterio.open(RGB) as rgb:
        profile=ndre.profile.copy()
        profile.update(count=1,dtype='uint8',nodata=0,compress='DEFLATE',predictor=2,
                       tiled=True,bigtiff='IF_SAFER')
        mask_path=OUT/'rgb_low_greenness_exg_005_screen.tif'
        with (
            WarpedVRT(rgb,crs=ndre.crs,transform=ndre.transform,width=ndre.width,
                       height=ndre.height,resampling=Resampling.bilinear) as aligned,
            rasterio.open(mask_path,'w',**profile) as mask_dst,
        ):
            mask_dst.update_tags(
                SCREEN='ExG=(2G-R-B)/(R+G+B); low-greenness cue only; not manual mask or land-cover class',
                THRESHOLD=str(SCREEN_THRESHOLD),
                CODES='0 invalid/outside common-valid footprint; 1 ExG >= threshold; 2 ExG < threshold')
            for row in grids.itertuples():
                col,row_index=int(row.grid_col),int(row.grid_row)
                xoff,yoff=col*400,row_index*400
                width=min(400,ndre.width-xoff);height=min(400,ndre.height-yoff)
                if width<=0 or height<=0:continue
                window=Window(xoff,yoff,width,height)
                values=ndre.read(1,window=window)
                common_valid=(common.read_masks(1,window=window)>0)&np.isfinite(values)
                rgb_values=aligned.read([1,2,3],window=window).astype(np.float32)
                rgb_valid=aligned.read_masks(1,window=window)>0
                valid=common_valid&rgb_valid
                red,green,blue=rgb_values
                exg=(2*green-red-blue)/np.maximum(red+green+blue,1)
                screen=np.zeros((height,width),dtype=np.uint8)
                screen[valid]=1
                screen[valid&(exg<SCREEN_THRESHOLD)]=2
                mask_dst.write(screen,1,window=window)
                rec=dict(region_id=int(row.region_id),grid_row=row_index,grid_col=col,
                         eligible=bool(row.eligible),ndre_median=float(row.ndre_median),
                         ndre_percentile=float(row.ndre_percentile_rank),
                         common_valid_pixels=int(common_valid.sum()),rgb_valid_pixels=int(valid.sum()),
                         rgb_coverage_of_common=float(valid.sum()/common_valid.sum()) if common_valid.any() else np.nan,
                         manual_annotation_available=int(row.region_id) in manual_ids,
                         exg_median=float(np.median(exg[valid])) if valid.any() else np.nan)
                for threshold in THRESHOLDS:
                    rec[f'low_greenness_fraction_exg_{threshold:.2f}']=float(np.count_nonzero(valid&(exg<threshold))/valid.sum()) if valid.any() else np.nan
                records.append(rec)
                print(f'grid {row.region_id}: RGB coverage {rec["rgb_coverage_of_common"]:.1%}',flush=True)
    table=pd.DataFrame(records).sort_values('region_id').reset_index(drop=True)
    manual=pd.read_csv(MANUAL_RESULTS)
    manual=manual[manual.mask_buffer_m==0][['region_id','excluded_fraction']].rename(
        columns={'excluded_fraction':'manual_mask_excluded_fraction'})
    table=table.merge(manual,on='region_id',how='left',validate='one_to_one')
    table['exg_vs_manual_mask_difference']=table['low_greenness_fraction_exg_0.05']-table['manual_mask_excluded_fraction']
    table.to_csv(OUT/'rgb_low_greenness_by_grid.csv',index=False,encoding='utf-8-sig')

    zones=gpd.read_file(ZONES)
    display=zones.merge(table[['region_id','low_greenness_fraction_exg_0.05','manual_annotation_available']],
                        on='region_id',validate='one_to_one')
    fig,ax=plt.subplots(figsize=(8,11),layout='constrained')
    display.plot(column='low_greenness_fraction_exg_0.05',ax=ax,cmap='YlGnBu',vmin=0,vmax=.15,
                 edgecolor='white',linewidth=.25,legend=True,
                 legend_kwds={'label':'RGB low-greenness fraction (ExG < 0.05; scale capped at 15%)'})
    ax.set_title('RGB low-greenness screening by grid\nReview cue only; not soil or operation classification')
    ax.set_axis_off()
    fig.savefig(OUT/'rgb_low_greenness_by_grid.png',dpi=220)
    plt.close(fig)

    eligible=table[table.eligible]
    priorities=eligible[eligible['low_greenness_fraction_exg_0.05']>=.10]
    manual_comparison=table[table.manual_mask_excluded_fraction.notna()]
    summary=dict(
        method='Per-grid Excess Green (ExG) threshold sensitivity on RGB co-registered to the NDRE grid.',
        formula='ExG=(2G-R-B)/(R+G+B); thresholds 0.02, 0.05, 0.08.',
        interpretation='Low ExG is a low-greenness screening cue only. Bare soil, wheel tracks, sparse cover and shadow are not separated or confirmed by this method.',
        grids=len(table),eligible_grids=int(table.eligible.sum()),
        grids_with_manual_annotation=len(manual_ids),
        rgb_coverage_median=float(eligible.rgb_coverage_of_common.median()),
        eligible_low_greenness_fraction_quantiles={str(q):float(eligible['low_greenness_fraction_exg_0.05'].quantile(q)) for q in (0,.25,.5,.75,.9,1)},
        eligible_grids_over_10pct_at_exg_005=int((eligible['low_greenness_fraction_exg_0.05']>=.1).sum()),
        eligible_grids_over_25pct_at_exg_005=int((eligible['low_greenness_fraction_exg_0.05']>=.25).sum()),
        eligible_grid_ids_over_10pct_at_exg_005=priorities.region_id.astype(int).tolist(),
        seven_manual_masks_median_absolute_difference_at_exg_005=float(manual_comparison.exg_vs_manual_mask_difference.abs().median()),
        seven_manual_masks_comparison=manual_comparison[['region_id','manual_mask_excluded_fraction','low_greenness_fraction_exg_0.05','exg_vs_manual_mask_difference']].to_dict(orient='records'),
        output_raster=str(mask_path.relative_to(ROOT)),
        output_table=str((OUT/'rgb_low_greenness_by_grid.csv').relative_to(ROOT)),
        output_figure=str((OUT/'rgb_low_greenness_by_grid.png').relative_to(ROOT)))
    (OUT/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    (OUT/'README.md').write_text(
        '# 全网格 RGB 低绿度初筛\n\n'
        '对331个原始网格读取已配准RGB正射，按NDRE公共有效像元范围计算ExG，并比较0.02、0.05、0.08三个阈值。0.05仅为显示掩膜的参考阈值。对原有7个人工掩膜格另列比例差，用作初步一致性检查，不视为语义分类精度验证。\n\n'
        'ExG低值表示RGB颜色的绿色成分相对较弱，只用于筛查应优先查看的网格。它不能区分裸土、车辙、阴影、稀疏植被或局部颜色变化，也不表示已完成逐格人工核查。现有人工多边形仍仅覆盖7个候选格。\n\n'
        '所有输出使用原始region_id；未改写任何指数、风险分区或处方结果。GeoTIFF像元值：0为无效/无公共覆盖，1为ExG≥0.05，2为ExG<0.05。\n',encoding='utf-8')
    print(json.dumps(summary,ensure_ascii=False,indent=2))


if __name__=='__main__':main()
