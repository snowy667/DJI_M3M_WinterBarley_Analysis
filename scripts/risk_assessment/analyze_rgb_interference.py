"""核查田边缓冲敏感性；后续RGB分析在同一成果目录保存。"""
from pathlib import Path
import json
import numpy as np
import pandas as pd
import geopandas as gpd
import rasterio
from rasterio.features import geometry_mask
from rasterio.windows import Window, transform as window_transform
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
try:
    from .analyze_nitrogen_risk import rank_values
except ImportError:
    from analyze_nitrogen_risk import rank_values

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'outputs/rgb_interference'
DATA=ROOT.parent/'M3M_WinterBarley_Dataset/M3M_WinterBarley_Dataset'

def main():
    """对比不同田边缓冲距离下的NDRE百分位与面积变化，并在同一结果目录保存RGB核查材料。"""
    OUT.mkdir(exist_ok=True)
    (OUT/'tables').mkdir(exist_ok=True)
    (OUT/'figures').mkdir(exist_ok=True)
    frame=pd.read_csv(ROOT/'outputs/nitrogen_risk/tables/nitrogen_region_statistics.csv')
    eligible=frame[frame.eligible].copy()
    boundary=gpd.read_file(DATA/'boundary.gpkg').to_crs('EPSG:32633')
    field=boundary.geometry.union_all()
    buffers={d:field.buffer(-d) for d in (0,5,10,20)}
    hist=np.zeros(100000,dtype=np.int64)
    ndre_path=ROOT/'outputs/indices/winterbarley_ndre.tif'
    validity=ROOT/'outputs/nitrogen_risk/rasters/ndre_signed_rank_deviation.tif'
    with rasterio.open(ndre_path) as src, rasterio.open(validity) as ref:
        for _,win in src.block_windows(1):
            values=src.read(1,window=win)
            valid=ref.read_masks(1,window=win)>0
            ids=np.clip(((values[valid].astype(np.float64)+1)/2*100000).astype(int),0,99999)
            hist+=np.bincount(ids,minlength=100000)
        np.savez_compressed(OUT/'ndre_reference_histogram.npz',histogram=hist)
        records=[]
        for r in eligible.itertuples():
            win=Window(int(r.grid_col)*400,int(r.grid_row)*400,min(400,src.width-int(r.grid_col)*400),min(400,src.height-int(r.grid_row)*400))
            values=src.read(1,window=win)
            valid=ref.read_masks(1,window=win)>0
            for d,polygon in buffers.items():
                mask=geometry_mask([polygon.__geo_interface__],values.shape,window_transform(win,src.transform),invert=True)
                use=valid & mask
                median=float(np.median(values[use])) if use.any() else np.nan
                rank=float(rank_values(np.array([median]),hist,(-1,1))[0]) if use.any() else np.nan
                records.append(dict(region_id=r.region_id,buffer_m=d,remaining_pixels=int(use.sum()),remaining_area_m2=float(use.sum()*abs(src.transform.a*src.transform.e)),retained_fraction=float(use.sum()/max(valid.sum(),1)),ndre_median=median,percentile=100*rank,signed_deviation=2*rank-1,tail=(abs(2*rank-1)>=.8 if use.any() else False),original_candidate=abs(r.signed_deviation)>=.8))
    pd.DataFrame(records).to_csv(OUT/'tables/edge_buffer_sensitivity.csv',index=False,encoding='utf-8-sig')
    bands=pd.cut(eligible.boundary_distance_m,[0,10,20,40,80,np.inf],right=False)
    grouped=eligible.groupby(bands,observed=True).agg(grid_count=('region_id','size'),ndre_median=('ndre_median','median'),candidate_count=('two_sided_deviation',lambda a:int((a>=.8).sum())))
    grouped.to_csv(OUT/'tables/edge_distance_groups.csv',encoding='utf-8-sig')
    plt.rcParams['font.sans-serif']=['Microsoft YaHei']
    plt.rcParams['axes.unicode_minus']=False
    result=pd.DataFrame(records)
    fig,axes=plt.subplots(1,2,figsize=(11,4.5),layout='constrained')
    axes[0].scatter(eligible.boundary_distance_m,eligible.ndre_median,s=12,alpha=.6)
    axes[0].set(xlabel='网格中心距边界 / m',ylabel='NDRE 中位数')
    for rid,g in result[result.original_candidate].groupby('region_id'):
        axes[1].plot(g.buffer_m,g.ndre_median,'o-',label=str(rid))
    axes[1].set(xlabel='排除田边内侧宽度 / m',ylabel='保留像元 NDRE 中位数',xticks=[0,5,10,20])
    axes[1].legend(title='候选格',fontsize=8,ncol=2)
    fig.savefig(OUT/'figures/edge_sensitivity.png',dpi=180)
    print(grouped.to_string())
    print(result[result.original_candidate].to_string(index=False))

if __name__=='__main__':main()
