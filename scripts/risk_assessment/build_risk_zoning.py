"""Preliminary NDRE risk zoning from existing region statistics.

Run with the project's geospatial Python environment. No nitrogen calibration
or causal probability is inferred. Original indices and reports are not edited.
"""
from pathlib import Path
import hashlib
import json
import numpy as np
import pandas as pd
import geopandas as gpd
import rasterio
from rasterio.transform import Affine
from shapely.geometry import box, mapping
from shapely.ops import transform as transform_geometry
from pyproj import Transformer
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Patch
import matplotlib.patheffects as pe

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / "outputs/nitrogen_risk"
RGB = ROOT / "outputs/rgb_interference"
OUT = ROOT / "outputs/risk_zoning"
NAMES = {0: "覆盖不足未分级", 1: "常规观察区", 2: "中等相对风险区", 3: "较高相对风险区"}
COLORS = {0: "#d5d5d5", 1: "#cbe3d6", 2: "#f5c46d", 3: "#c84343"}


def assign(percentile, eligible, high=10., medium=20.):
    """依据既定NDRE百分位阈值把合格网格划分为相对风险等级，覆盖不足格单独保留为未分级。"""
    return np.where(~eligible, 0, np.where(percentile <= high, 3,
                    np.where(percentile <= medium, 2, 1))).astype(np.uint8)


def main():
    """读取逐格指数统计，执行相对风险分区并导出网格、汇总统计和地图。"""
    for folder in ("tables", "figures", "vectors", "rasters"):
        (OUT / folder).mkdir(parents=True, exist_ok=True)
    source = BASE / "tables/nitrogen_region_statistics.csv"
    f = pd.read_csv(source)
    s = json.loads((BASE / "analysis_summary.json").read_text(encoding="utf-8"))
    info = s["grid"]
    if not f.eligible.isin([True, False]).all():
        raise ValueError("Eligibility column must be boolean")
    f["risk_code"] = assign(f.ndre_percentile_rank, f.eligible)
    f["risk_class"] = f.risk_code.map(NAMES)
    f["review_note"] = "未完成逐格RGB掩膜核查"
    notes = {176: "田边及可见背景影响明显；需核查冠层和混合像元",
             212: "作业带有贡献；端部判断对描边敏感",
             241: "背景排除后低端持续；原多光谱局部模糊待复核"}
    refs = [171, 174, 194, 195]
    for rid, note in notes.items():
        f.loc[f.region_id == rid, "review_note"] = note
    f.loc[f.region_id.isin(refs), "review_note"] = "已核查相对高端参照；未验证足氮"
    f.loc[~f.eligible, "review_note"] = "覆盖不足80%；不参与风险等级推断"
    f["is_relative_high_reference"] = f.region_id.isin(refs)
    records = []
    total = f.valid_area_m2.sum()
    classified = f.loc[f.eligible, "valid_area_m2"].sum()
    for code in (3, 2, 1, 0):
        g = f[f.risk_code == code]
        records.append(dict(risk_code=code, risk_class=NAMES[code], grid_count=len(g),
                            valid_area_m2=g.valid_area_m2.sum(),
                            valid_area_ha=g.valid_area_m2.sum()/10000,
                            percent_classified_area=g.valid_area_m2.sum()/classified*100 if code else np.nan,
                            percent_all_valid_area=g.valid_area_m2.sum()/total*100))
    areas = pd.DataFrame(records)
    sensitive = []
    for cutoff in (5., 10., 15.):
        codes = assign(f.ndre_percentile_rank, f.eligible, cutoff, 20.)
        row = {"high_cutoff_percentile": cutoff, "medium_upper_percentile": 20.}
        for code, label in ((3, "high"), (2, "medium"), (1, "observe")):
            select = codes == code
            row[f"{label}_grids"] = int(select.sum())
            row[f"{label}_area_m2"] = float(f.loc[select, "valid_area_m2"].sum())
        sensitive.append(row)
    sensitivity = pd.DataFrame(sensitive)
    mask = pd.read_csv(RGB / "tables/manual_background_sensitivity.csv")
    edge = pd.read_csv(RGB / "tables/edge_buffer_sensitivity.csv")
    candidate_records = []
    for row in f[f.region_id.isin(notes.keys() | set(refs))].itertuples():
        m = mask[mask.region_id == row.region_id]
        e = edge[(edge.region_id == row.region_id) & (edge.buffer_m == 5)].iloc[0]
        base = m[m.mask_buffer_m == 0].iloc[0]
        candidate_records.append(dict(region_id=row.region_id, risk_class=row.risk_class,
            original_ndre=row.ndre_median, original_percentile=row.ndre_percentile_rank,
            edge5_percentile=e.percentile, edge5_retained_fraction=e.retained_fraction,
            mask_base_percentile=base.percentile_after,
            mask_min_percentile=m.percentile_after.min(), mask_max_percentile=m.percentile_after.max(),
            mask_tail_retained_settings=int(m.tail_after.sum()), mask_settings=len(m), review_note=row.review_note))
    review = pd.DataFrame(candidate_records)
    for table, name in ((f, "risk_grid_statistics"), (areas, "risk_class_areas"),
                        (sensitivity, "threshold_sensitivity"), (review, "priority_review")):
        table.to_csv(OUT / "tables" / f"{name}.csv", index=False, encoding="utf-8-sig")
    boundary = ROOT.parent / "M3M_WinterBarley_Dataset/M3M_WinterBarley_Dataset/boundary.gpkg"
    bg = gpd.read_file(boundary).to_crs(info["crs"])
    field = bg.geometry.union_all()
    tr = Affine(*info["grid_transform"])
    geo = []
    for r in f.itertuples():
        x0, y0 = tr * (r.grid_col, r.grid_row)
        x1, y1 = tr * (r.grid_col + 1, r.grid_row + 1)
        geo.append(box(min(x0,x1), min(y0,y1), max(x0,x1), max(y0,y1)).intersection(field))
    gdf = gpd.GeoDataFrame(f.copy(), geometry=geo, crs=info["crs"])
    to_wgs = Transformer.from_crs(info["crs"], 4326, always_xy=True).transform
    features = []
    for row in gdf.itertuples():
        if row.geometry.is_empty:
            continue
        props = {"region_id": int(row.region_id), "risk_code": int(row.risk_code),
                 "risk_class": row.risk_class, "ndre_median": float(row.ndre_median),
                 "ndre_percentile": float(row.ndre_percentile_rank),
                 "coverage_fraction": float(row.coverage_fraction),
                 "valid_area_m2": float(row.valid_area_m2), "review_note": row.review_note}
        features.append(dict(type="Feature", geometry=mapping(transform_geometry(to_wgs, row.geometry)), properties=props))
    (OUT / "vectors/risk_zones_20m.geojson").write_text(json.dumps(dict(type="FeatureCollection", features=features), ensure_ascii=False), encoding="utf-8")
    array = np.full((info["grid_rows"], info["grid_cols"]), 255, dtype=np.uint8)
    array[f.grid_row, f.grid_col] = f.risk_code
    with rasterio.open(OUT / "rasters/risk_zones_20m.tif", "w", driver="GTiff", height=array.shape[0], width=array.shape[1], count=1,
                       dtype="uint8", crs=info["crs"], transform=tr, nodata=255, compress="deflate") as dst:
        dst.write(array, 1)
        dst.update_tags(classes=json.dumps(NAMES, ensure_ascii=False), interpretation="NDRE relative screening only; no measured nitrogen validation")
    plt.rcParams.update({"font.sans-serif": ["Microsoft YaHei"], "axes.unicode_minus": False})
    fig, ax = plt.subplots(figsize=(7.4, 8.0))
    fig.subplots_adjust(left=.12, right=.97, bottom=.10, top=.94)
    gdf.plot(ax=ax, color=[COLORS[int(x)] for x in f.risk_code], edgecolor="white", linewidth=.25)
    bg.boundary.plot(ax=ax, color="#555555", linewidth=.65)
    ref = gdf[gdf.region_id.isin(refs)]
    ref.boundary.plot(ax=ax, color="#2b6ca3", linewidth=1.2)
    for rid, offset in {176:(45,-12), 212:(-85,-25), 241:(90,-10)}.items():
        row = f[f.region_id == rid].iloc[0]
        ax.annotate(str(rid), (row.center_easting_m, row.center_northing_m), xytext=offset,
                    textcoords="offset points", fontsize=11, weight="bold", color="#6c1721",
                    arrowprops=dict(arrowstyle="-", color="#6c1721", lw=.8),
                    path_effects=[pe.withStroke(linewidth=2.5, foreground="white")])
    ax.set_title("潜在氮营养胁迫相对风险分区", fontsize=14, pad=12)
    handles = [Patch(facecolor=COLORS[k], label=NAMES[k]) for k in (3,2,1,0)]
    handles.append(Patch(facecolor="none", edgecolor="#2b6ca3", label="相对高端参照格"))
    ax.legend(handles=handles, loc="upper left", bbox_to_anchor=(.01,.98), fontsize=9,
              frameon=False, labelspacing=.8)
    ax.set_xlabel("东坐标 / m   EPSG:32633")
    ax.set_ylabel("北坐标 / m")
    ax.ticklabel_format(useOffset=False, style="plain", axis="both")
    ax.tick_params(labelsize=8)
    xmin,ymin,xmax,ymax = field.bounds
    ax.set_xlim(xmin-140,xmax+90)
    ax.set_ylim(ymin-25,ymax+25)
    ax.annotate("北", xy=(xmin-70,ymax-270), xytext=(xmin-70,ymax-345), ha="center",
                arrowprops=dict(arrowstyle="->",lw=1.2))
    ax.plot([xmin+30,xmin+130],[ymin+30,ymin+30],color="black",lw=2)
    ax.text(xmin+80,ymin+43,"100 m",ha="center",fontsize=9)
    fig.savefig(OUT / "figures/risk_zones_20m.png", dpi=230)
    plt.close(fig)
    payload = dict(grid_rows=len(f), eligible_grids=int(f.eligible.sum()), total_valid_area_m2=float(total),
        classified_valid_area_m2=float(classified), area_statistics=areas.fillna("").to_dict("records"),
        threshold_sensitivity=sensitive, high_grid_ids=f.loc[f.risk_code==3,"region_id"].tolist(),
        medium_grid_ids=f.loc[f.risk_code==2,"region_id"].tolist(),
        rules={"high":"P<=10", "medium":"10<P<=20", "observe":"P>20", "minimum_coverage":.8,
               "percentile_reference":"original whole-field common-valid pixel NDRE histogram", "risk_basis":"original region median; masking only adds review flags"},
        source_sha256={str(path.relative_to(ROOT)):hashlib.sha256(path.read_bytes()).hexdigest() for path in
            [source, BASE/"analysis_summary.json", RGB/"tables/manual_background_sensitivity.csv", RGB/"tables/edge_buffer_sensitivity.csv"]})
    (OUT / "zoning_summary.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT / "README.md").write_text("# 潜在氮营养胁迫相对风险分区\n\n"
        "复现：项目Python环境运行 scripts/risk_assessment/build_risk_zoning.py。主分级使用原20米网格中位数的全田像元百分位，P≤10较高，10<P≤20中等，P>20常规观察。覆盖不足80%的格标为未分级。\n\n"
        "区域面积使用原共同有效像元数乘像元面积，不能用网格数乘400代替。CSV同时记录已分级有效面积占比和全部有效面积占比。地图矢量轮廓为网格与田界相交的示意范围，不等于全部像元均有效。\n\n"
        "掩膜和田边排除仅追加核查标记，不重新定义全田百分位或自动替代原始等级。中等区尚未做逐格RGB掩膜核查。高端参照格不视为氮过量或已知足氮。\n\n"
        "本分区是未经过实测氮素标定的相对筛查结果，不是胁迫概率、严重程度或施肥处方。\n", encoding="utf-8")
    # Partition and raster codes must agree with the original valid-pixel basis.
    assert len(f) == 331 and f.region_id.is_unique
    assert int((f.risk_code>0).sum()) == 243
    assert np.isclose(areas.valid_area_m2.sum(), s["valid_area_m2"])
    assert np.isclose(areas.loc[areas.risk_code>0,"percent_classified_area"].sum(),100.)
    assert set(payload["high_grid_ids"]) == {176,212,241}
    print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
