"""Create georeferenced display previews of existing scientific raster products.

Scalar source values and original full-resolution statistics remain separate
from display stretching. Existing growth classes are sampled with nearest
neighbour, never reclassified after downsampling.
"""
from pathlib import Path
import json
import sys
from datetime import datetime,timezone
import numpy as np
import pandas as pd
import rasterio
from rasterio.enums import Resampling
from rasterio.features import geometry_mask
from rasterio.transform import Affine,array_bounds
from rasterio.warp import calculate_default_transform,reproject,transform_bounds
from PIL import Image
import geopandas as gpd

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'src'))
from m3m.platform import load_catalog,project_path

def main():
    """收集已完成的指数、影像和长势成果，生成带地理范围的轻量预览及统计清单。"""
    out=ROOT/'app/data/rasters';out.mkdir(parents=True,exist_ok=True)
    meta=load_catalog()[0]
    field=gpd.read_file(project_path(meta['grid_file'])).to_crs(3857).geometry.union_all()
    ms=ROOT/'outputs/orthomosaic/winterbarley_reflectance_orthomosaic_4band_repaired.tif'
    records=[]
    with rasterio.open(ms) as src:
        ratio=1200/max(src.height,src.width)
        h,w=round(src.height*ratio),round(src.width*ratio)
        sample_transform=src.transform*Affine.scale(src.width/w,src.height/h)
        dst_tr,dw,dh=calculate_default_transform(src.crs,'EPSG:3857',w,h,*src.bounds)
        utm_crs=src.crs
        print('Reading multispectral bands',flush=True)
        bands=src.read([1,2,3,4],out_shape=(4,h,w),resampling=Resampling.average)
        alpha=src.read(5,out_shape=(h,w),resampling=Resampling.nearest)>0
    inside=geometry_mask([field.__geo_interface__],(dh,dw),dst_tr,invert=True)
    bbox3857=array_bounds(dh,dw,dst_tr)
    bounds=list(transform_bounds('EPSG:3857','EPSG:4326',*bbox3857))
    projected={}
    def warp(values,tr,crs,resampling=Resampling.bilinear):
        """将源图层按目标坐标系、范围和尺寸重投影或重采样到平台预览网格。"""
        target=np.full((dh,dw),np.nan,dtype='float32')
        reproject(np.asarray(values,dtype='float32'),target,src_transform=tr,src_crs=crs,
                  dst_transform=dst_tr,dst_crs='EPSG:3857',src_nodata=np.nan,dst_nodata=np.nan,
                  resampling=resampling,num_threads=2)
        target[~inside]=np.nan
        return target
    def source_info(path):
        """读取栅格尺寸、坐标系、波段说明和NoData等来源元信息。"""
        with rasterio.open(path) as d:
            return dict(source=str(path.relative_to(ROOT)),source_bytes=path.stat().st_size,
                        source_mtime_utc=datetime.fromtimestamp(path.stat().st_mtime,timezone.utc).isoformat(),
                        source_width=d.width,source_height=d.height,source_crs=str(d.crs),source_pixel_m=[abs(d.transform.a),abs(d.transform.e)])
    def stretch(a):
        """按有效像元分位范围拉伸显示值；只调整预览亮度，不改变源栅格。"""
        finite=a[np.isfinite(a)]
        lo,hi=np.quantile(finite,[.02,.98]);image=np.clip((np.nan_to_num(a,nan=float(lo))-lo)/max(hi-lo,1e-12),0,1)
        return (image*255).astype('uint8'),[float(lo),float(hi)]
    for name,i in [('red',0),('green',1),('nir',2),('rededge',3)]:
        a=bands[i].astype('float32');a[~alpha]=np.nan
        a=warp(a,sample_transform,utm_crs)
        projected[name]=a
        gray,limits=stretch(a)
        rgba=np.stack([gray,gray,gray,np.isfinite(a).astype('uint8')*255],axis=-1)
        Image.fromarray(rgba).save(out/f'{name}.png')
        records.append(dict(id=name,label={'red':'Red 红光','green':'Green 绿光','nir':'NIR 近红外','rededge':'RedEdge 红边'}[name],group='multispectral',kind='grayscale',png=f'app/data/rasters/{name}.png',stretch=limits,**source_info(ms)))
    def composition(identifier,label,channels):
        """按指定波段顺序组合RGB或假彩色预览，并处理无效像元透明度。"""
        rgb=[stretch(projected[x])[0] for x in channels]
        valid=np.logical_and.reduce([np.isfinite(projected[x]) for x in channels])
        Image.fromarray(np.stack(rgb+[valid.astype('uint8')*255],axis=-1)).save(out/f'{identifier}.png')
        records.append(dict(id=identifier,label=label,group='multispectral',kind='rgb',channels=channels,png=f'app/data/rasters/{identifier}.png',**source_info(ms)))
    composition('false_color','假彩色 NIR / Red / Green',['nir','red','green'])
    composition('rededge_color','红边组合 NIR / RedEdge / Red',['nir','rededge','red'])
    rgbpath=ROOT/'outputs/rgb_interference/rasters/rgb_registered_5cm.tif'
    if rgbpath.exists():
        print('Reading registered RGB',flush=True)
        with rasterio.open(rgbpath) as src:
            rr=1200/max(src.height,src.width);rh,rw=round(src.height*rr),round(src.width*rr)
            tr=src.transform*Affine.scale(src.width/rw,src.height/rh)
            rgb=src.read([1,2,3],out_shape=(3,rh,rw),resampling=Resampling.average)
            ok=src.read(4,out_shape=(rh,rw),resampling=Resampling.nearest)>0
            values=[]
            for i in range(3):
                a=rgb[i].astype('float32');a[~ok]=np.nan;values.append(warp(a,tr,src.crs))
        rgba=np.stack([np.nan_to_num(x).clip(0,255).astype('uint8') for x in values]+[np.isfinite(values[0]).astype('uint8')*255],axis=-1)
        Image.fromarray(rgba).save(out/'rgb_registered.png')
        records.append(dict(id='rgb_registered',label='RGB 配准正射',group='multispectral',kind='rgb',png='app/data/rasters/rgb_registered.png',registration='RGB Red到多光谱Red的全局相似变换',**source_info(rgbpath)))
    index_stats=pd.read_csv(ROOT/'outputs/indices/vegetation_index_summary.csv').set_index('index')
    scalars={}
    for identifier,label,group,path in [
        ('ndvi','NDVI','index',ROOT/'outputs/indices/winterbarley_ndvi.tif'),
        ('ndre','NDRE','index',ROOT/'outputs/indices/winterbarley_ndre.tif'),
        ('evi2','EVI2','index',ROOT/'outputs/indices/winterbarley_evi2.tif'),
        ('growth_score','EVI2 + NDRE 相对长势分数','growth',ROOT/'outputs/proxy_indicator_experiment_four_way/proxy_evi2_ndre_50_50.tif'),
        ('growth_class','EVI2 + NDRE 长势五级分区','growth',ROOT/'outputs/proxy_indicator_experiment_four_way/proxy_evi2_ndre_50_50_quintile.tif')]:
        print('Reading',identifier,flush=True)
        with rasterio.open(path) as src:
            rr=1200/max(src.height,src.width);sh,sw=round(src.height*rr),round(src.width*rr)
            categorical=identifier=='growth_class'
            a=src.read(1,out_shape=(sh,sw),resampling=Resampling.nearest if categorical else Resampling.average).astype('float32')
            a[a==src.nodata]=np.nan
            tr=src.transform*Affine.scale(src.width/sw,src.height/sh)
            values=warp(a,tr,src.crs,Resampling.nearest if categorical else Resampling.bilinear)
        scalars[identifier]=values
        item=dict(id=identifier,label=label,group=group,kind='categorical' if categorical else 'scalar',**source_info(path))
        if group=='index':item['statistics']=index_stats.loc[identifier.upper()].to_dict()
        records.append(item)
    np.savez_compressed(out/'scalar_previews.npz',**scalars)
    candidates=pd.read_csv(ROOT/'outputs/proxy_indicator_experiment_four_way/proxy_candidate_summary.csv')
    score=candidates[candidates.candidate=='proxy_evi2_ndre_50_50'].iloc[0].to_dict()
    area=pd.read_csv(ROOT/'outputs/proxy_indicator_experiment_four_way/proxy_quintile_area.csv')
    area=area[area.candidate=='proxy_evi2_ndre_50_50'].to_dict(orient='records')
    manifest=dict(dataset_id=meta['id'],preview_width=dw,preview_height=dh,preview_crs='EPSG:3857',
                  bounds_wgs84=bounds,preview_pixel_mercator_m=[abs(dst_tr.a),abs(dst_tr.e)],
                  note='显示预览经降采样并投影；统计沿用原全分辨率成果。单波段及组合按预览有效像元2—98百分位拉伸。',
                  scalar_file='app/data/rasters/scalar_previews.npz',layers=records,
                  growth_statistics=score,growth_class_areas=area,
                  growth_grid_thresholds=[score[x] for x in ['q20_score','q40_score','q60_score','q80_score']])
    (out/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
    print('Saved',len(records),'layers',dw,dh,flush=True)

if __name__=='__main__':main()
