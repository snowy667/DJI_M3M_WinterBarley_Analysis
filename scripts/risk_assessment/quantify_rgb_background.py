"""将人工目视识别的明显裸露带/车辙掩膜叠加到原始NDRE网格；保留标注与缓冲敏感性。"""
from pathlib import Path
import json
import cv2
import numpy as np
import pandas as pd
import rasterio
from rasterio.windows import Window
from scipy.ndimage import distance_transform_edt
from shapely.geometry import LineString
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
try:
    from .analyze_nitrogen_risk import rank_values
except ImportError:
    from analyze_nitrogen_risk import rank_values

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'outputs/rgb_interference'

def main():
    """读取人工标注的RGB背景掩膜，把标注区域叠加到原始NDRE网格并计算掩膜敏感性统计。"""
    labels=json.loads((OUT/'rgb_manual_annotations.json').read_text(encoding='utf-8'))
    frame=pd.read_csv(ROOT/'outputs/nitrogen_risk/tables/candidate_review_list.csv')
    hist=np.load(OUT/'ndre_reference_histogram.npz')['histogram']
    plt.rcParams['font.sans-serif']=['Microsoft YaHei']
    plt.rcParams['axes.unicode_minus']=False
    fig,axes=plt.subplots(2,4,figsize=(14,8),layout='constrained')
    fig_raw,axes_raw=plt.subplots(2,4,figsize=(14,8),layout='constrained')
    records=[]
    with rasterio.open(ROOT/'outputs/indices/winterbarley_ndre.tif') as src,rasterio.open(ROOT/'outputs/nitrogen_risk/rasters/ndre_signed_rank_deviation.tif') as valid_src:
        for ax,row in zip(axes.flat,frame.itertuples()):
            label=labels[str(row.region_id)]
            image=cv2.cvtColor(cv2.imread(str(OUT/'figures'/f'grid_{row.region_id}_rgb.png')),cv2.COLOR_BGR2RGB)
            mask=np.zeros((400,400),np.uint8)
            for polygon in label['polygons']:
                cv2.fillPoly(mask,[np.array(polygon,np.int32)],1)
            for path in label.get('paths',[]):
                polygon=LineString(path['points']).buffer(path['width']/2)
                cv2.fillPoly(mask,[np.array(polygon.exterior.coords,np.int32)],1)
            mask=mask>0
            win=Window(row.grid_col*400,row.grid_row*400,400,400)
            ndre=src.read(1,window=win)
            valid=valid_src.read_masks(1,window=win)>0
            for delta_m in [-.5,0,.5,1]:
                sampling=(abs(src.transform.e),abs(src.transform.a))
                if delta_m<0:
                    m=mask & (distance_transform_edt(mask,sampling=sampling)>abs(delta_m))
                elif delta_m>0 and mask.any():
                    m=mask | (distance_transform_edt(~mask,sampling=sampling)<=delta_m)
                else:m=mask
                use=valid&~m
                med=float(np.median(ndre[use])) if use.any() else np.nan
                rank=float(rank_values(np.array([med]),hist,(-1,1))[0])*100
                records.append(dict(region_id=row.region_id,mask_buffer_m=delta_m,interpretation=label['observation'],excluded_fraction=float((valid&m).sum()/valid.sum()),remaining_pixels=int(use.sum()),ndre_before=row.ndre_median,ndre_after=med,percentile_after=rank,tail_after=bool(rank<=10 or rank>=90)))
            ax.imshow(image)
            if mask.any():ax.contour(mask,levels=[.5],colors=['red'],linewidths=.8)
            ax.set_title(f'{row.region_id}  目视排除 {100*(mask&valid).sum()/valid.sum():.1f}%')
            ax.set_axis_off()
            raw_ax=axes_raw.flat[list(frame.region_id).index(row.region_id)]
            raw_ax.imshow(image);raw_ax.set_title(f'{row.region_id}  NDRE={row.ndre_median:.3f}');raw_ax.set_axis_off()
            with rasterio.open(OUT/'rasters'/f'grid_{row.region_id}_manual_background.tif','w',driver='GTiff',width=400,height=400,count=1,dtype='uint8',crs=src.crs,transform=src.window_transform(win),compress='deflate') as dst:dst.write(mask.astype('uint8'),1)
        axes.flat[-1].set_axis_off()
        axes_raw.flat[-1].set_axis_off()
    fig.savefig(OUT/'figures/manual_background_overlay.png',dpi=180)
    fig_raw.savefig(OUT/'figures/candidate_rgb_grid_crops.png',dpi=180)
    pd.DataFrame(records).to_csv(OUT/'tables/manual_background_sensitivity.csv',index=False,encoding='utf-8-sig')
    print(pd.DataFrame(records).query('mask_buffer_m==0').to_string(index=False))

if __name__=='__main__':main()
