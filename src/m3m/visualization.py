"""Portable scientific raster previews and legends for the analysis platform."""
from io import BytesIO
import base64,json
import numpy as np
from PIL import Image
from .platform import project_path

GROWTH_COLORS=['#b94d40','#e4a95e','#efe2a0','#9cbd76','#28654d']
GROWTH_LABELS=['相对低','相对偏低','中间','相对偏高','相对高']

def load_layers(metadata):
    """读取图层清单和压缩数组，验证数据集 ID 及预览数组尺寸一致后返回。"""
    manifest=json.loads(project_path(metadata['raster_manifest']).read_text(encoding='utf-8'))
    if manifest['dataset_id']!=metadata['id']:raise ValueError('影像与当前数据记录不匹配')
    with np.load(project_path(manifest['scalar_file']),allow_pickle=False) as source:
        arrays={key:source[key] for key in source.files}
    expected=(manifest['preview_height'],manifest['preview_width'])
    if any(a.shape!=expected for a in arrays.values()):raise ValueError('预览图层网格不一致')
    return manifest,arrays

def rgb_hex(color):return [int(color[i:i+2],16) for i in (1,3,5)]

def scalar_png(values,low,high,categorical=False):
    """将连续数值或五级类别映射为 RGBA 像元并编码成 PNG；无效值透明，显示拉伸不改原值。"""
    valid=np.isfinite(values)
    if categorical:
        palette=np.array([rgb_hex(c) for c in GROWTH_COLORS],dtype='uint8')
        indices=np.clip(np.nan_to_num(values,nan=1).astype(int)-1,0,4)
        rgb=palette[indices]
    else:
        if not np.isfinite([low,high]).all() or high<=low:raise ValueError('显示范围上限必须大于下限')
        z=np.clip((np.nan_to_num(values,nan=low)-low)/(high-low),0,1)
        colors=np.array([rgb_hex('#ae4a32'),rgb_hex('#f2e9b4'),rgb_hex('#206c4a')])
        idx=np.minimum((z*2).astype(int),1)
        rgb=(colors[idx]+(colors[idx+1]-colors[idx])*(z*2-idx)[...,None]).astype('uint8')
    rgba=np.dstack([rgb,valid.astype('uint8')*255])
    output=BytesIO();Image.fromarray(rgba).save(output,format='PNG')
    return output.getvalue()

def png_uri(content):return 'data:image/png;base64,'+base64.b64encode(content).decode('ascii')
