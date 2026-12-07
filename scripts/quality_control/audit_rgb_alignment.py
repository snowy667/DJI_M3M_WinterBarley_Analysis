"""检查RGB与多光谱红波段的相对配准，输出候选格精确地理窗口。"""
from pathlib import Path
import json
import numpy as np
import pandas as pd
import cv2
import rasterio
from rasterio.vrt import WarpedVRT
from rasterio.enums import Resampling
from rasterio.transform import Affine
from rasterio.windows import from_bounds
from rasterio.shutil import copy as raster_copy
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'outputs/rgb_interference'
RGB=ROOT/'outputs/rgb_orthomosaic/winterbarley_rgb_orthomosaic_5cm.tif'
MS=ROOT/'outputs/orthomosaic/winterbarley_reflectance_orthomosaic_4band_qgis_fixed.tif'

def normalized(values, valid):
    """把不同尺度的波段值转换到可比较的显示区间，减少整体亮度范围差异对配准诊断的影响。"""
    low,high=np.percentile(values[valid],[2,98])
    result=np.clip((values-low)/(high-low)*255,0,255).astype('uint8')
    result[~valid]=0
    return cv2.createCLAHE(2,(16,16)).apply(result)

def main():
    """将RGB与多光谱红波段配准到共同网格，定位候选网格并输出地理窗口和对照图。"""
    (OUT/'figures').mkdir(exist_ok=True,parents=True)
    (OUT/'rasters').mkdir(exist_ok=True)
    (OUT/'tables').mkdir(exist_ok=True)
    with rasterio.open(MS) as ms,rasterio.open(RGB) as rgb:
        print('RGB',rgb.crs,rgb.shape,rgb.count,rgb.transform,flush=True)
        scale=5
        h,w=ms.height//scale,ms.width//scale
        tr=ms.transform*Affine.scale(ms.width/w,ms.height/h)
        kwargs=dict(crs=ms.crs,transform=tr,width=w,height=h,resampling=Resampling.bilinear)
        with WarpedVRT(ms,**kwargs) as ref,WarpedVRT(rgb,**kwargs) as mov:
            fixed=ref.read(1)
            moving=mov.read(1)
            valid=(ref.read_masks(1)>0)&(mov.read_masks(1)>0)&np.isfinite(fixed)&(fixed>=0)
        f=normalized(fixed,valid)
        m=normalized(moving,valid)
        mask=(valid.astype('uint8')*255)
        sift=cv2.SIFT_create(nfeatures=18000,contrastThreshold=.025)
        kf,df=sift.detectAndCompute(f,mask)
        km,dm=sift.detectAndCompute(m,mask)
        matches=cv2.BFMatcher().knnMatch(dm,df,k=2)
        good=[a for a,b in matches if a.distance<.7*b.distance]
        a=np.float32([km[g.queryIdx].pt for g in good])
        b=np.float32([kf[g.trainIdx].pt for g in good])
        rng=np.random.default_rng(42)
        order=rng.permutation(len(good))
        train=order[:int(.7*len(order))]
        hold=order[int(.7*len(order)):]
        matrix,inliers=cv2.estimateAffinePartial2D(a[train],b[train],method=cv2.RANSAC,ransacReprojThreshold=3,maxIters=10000)
        if matrix is None:raise RuntimeError('SIFT配准失败，须人工控制点核查')
        residual=np.linalg.norm(cv2.transform(a[hold,None,:],matrix)[:,0,:]-b[hold],axis=1)*abs(tr.a)
        hold_in=residual<1
        spread=np.ptp(a[train][inliers.ravel()>0],axis=0)*abs(tr.a)
        report=dict(rgb_path=str(RGB),matching_band='多光谱Red与RGB的Red',analysis_resolution_m=abs(tr.a),ratio_test=.7,matched_features=len(good),training_inliers=int(inliers.sum()),training_matches=len(train),holdout_matches=len(hold),holdout_within_1m=int(hold_in.sum()),holdout_inlier_median_m=float(np.median(residual[hold_in])) if hold_in.any() else None,holdout_inlier_p90_m=float(np.quantile(residual[hold_in],.9)) if hold_in.any() else None,inlier_span_m=spread.tolist(),matrix=matrix.tolist(),caveat='跨谱匹配点的留出残差为相对一致性，不能替代地面控制点绝对精度；错误描述子匹配用1米门槛剔除，剔除比例单独列出')
        print(json.dumps(report,ensure_ascii=False,indent=2),flush=True)
        (OUT/'registration.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        # 一次统一相似变换，避免逐候选格追随NDRE异常形状。
        if inliers.sum()<20 or hold_in.sum()<10 or min(spread)<80 or hold_in.mean()<.5:
            raise RuntimeError('自动配准有效控制点或空间覆盖不足，须人工核查')
        corr=tr*Affine(*matrix.ravel())*~tr
        newtr=corr*rgb.transform
        rgb_bounds=rgb.bounds
    aligned=OUT/'rasters/rgb_registered_5cm.tif'
    raster_copy(RGB,aligned,driver='GTiff',compress='DEFLATE',tiled=True,BIGTIFF='IF_SAFER')
    with rasterio.open(aligned,'r+') as dst:
        dst.transform=newtr
        dst.update_tags(REGISTRATION='global similarity RGB Red to MS Red',ACCURACY='relative matching only; no GCP')
    # 匹配诊断图，只画RANSAC支持的匹配。
    selected=np.flatnonzero(inliers.ravel())[:80]
    draw=[good[train[i]] for i in selected]
    pic=cv2.drawMatches(m,km,f,kf,draw,None,flags=2)
    cv2.imwrite(str(OUT/'figures/registration_matches.png'),pic)
    grids=pd.read_csv(ROOT/'outputs/nitrogen_risk/tables/candidate_review_list.csv')
    fig,axes=plt.subplots(2,4,figsize=(14,8),layout='constrained')
    plt.rcParams['font.sans-serif']=['Microsoft YaHei']
    plt.rcParams['axes.unicode_minus']=False
    records=[]
    with rasterio.open(aligned) as src,rasterio.open(MS) as ref:
        for ax,r in zip(axes.flat,grids.itertuples()):
            x0,y0=ref.transform*(r.grid_col*400,r.grid_row*400)
            x1,y1=ref.transform*((r.grid_col+1)*400,(r.grid_row+1)*400)
            with WarpedVRT(src,crs=ref.crs,transform=Affine((x1-x0)/400,0,x0,0,(y1-y0)/400,y0),width=400,height=400,resampling=Resampling.bilinear) as vrt:
                image=vrt.read([1,2,3]).transpose(1,2,0)
                ok=vrt.read_masks(1)>0
            cv2.imwrite(str(OUT/'figures'/f'grid_{r.region_id}_rgb.png'),cv2.cvtColor(image,cv2.COLOR_RGB2BGR))
            red=ref.read(1,window=rasterio.windows.Window(r.grid_col*400,r.grid_row*400,400,400))
            red_ok=ref.read_masks(1,window=rasterio.windows.Window(r.grid_col*400,r.grid_row*400,400,400))>0
            red_scaled=normalized(red,red_ok)
            compare=np.concatenate([image,np.repeat(red_scaled[:,:,None],3,axis=2)],axis=1)
            cv2.imwrite(str(OUT/'figures'/f'grid_{r.region_id}_rgb_ms_compare.png'),cv2.cvtColor(compare,cv2.COLOR_RGB2BGR))
            ax.imshow(image,extent=[x0,x1,y1,y0])
            ax.set_title(f'{r.region_id}  NDRE={r.ndre_median:.3f}')
            ax.ticklabel_format(style='plain',useOffset=False)
            ax.tick_params(labelsize=6)
            ax.set_axis_off()
            R,G,B=image.astype(float).transpose(2,0,1)
            exg=(2*G-R-B)/np.maximum(R+G+B,1)
            # 仅称低绿度候选，不能自动视为裸土或车辙。
            for threshold in [.02,.05,.08]:
                low=ok&(exg<threshold)
                records.append(dict(region_id=r.region_id,exg_threshold=threshold,rgb_coverage=float(ok.mean()),low_greenness_fraction=float(low.sum()/max(ok.sum(),1))))
        axes.flat[-1].axis('off')
    fig.savefig(OUT/'figures/candidate_rgb_grid_crops.png',dpi=180)
    pd.DataFrame(records).to_csv(OUT/'tables/rgb_low_greenness_sensitivity.csv',index=False,encoding='utf-8-sig')

if __name__=='__main__':main()
