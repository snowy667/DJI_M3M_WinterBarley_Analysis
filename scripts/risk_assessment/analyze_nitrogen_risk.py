"""分析 NDRE 双侧相对异常、航带条纹线索与空间聚集。"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
from datetime import datetime
from pathlib import Path

import geopandas as gpd
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import rasterio
from matplotlib.colors import BoundaryNorm, ListedColormap
from pyproj import Transformer
from rasterio.enums import Resampling
from rasterio.transform import Affine
from rasterio.windows import Window
from scipy import ndimage, signal, stats
from shapely.geometry import Point, box, mapping
from shapely.ops import transform as transform_geometry


ROOT = Path(__file__).resolve().parents[2]
NODATA = -9999.0
INDEX_LIMITS = {"ndvi": (-1.0, 1.0), "ndre": (-1.0, 1.0), "evi2": (-2.5 / 3.4, 1.25)}
LABELS = ["低值端 P0–10", "偏低 P10–20", "中间 P20–80", "偏高 P80–90", "高值端 P90–100"]
COLORS = ["#2166ac", "#92c5de", "#f1f1e8", "#f4a582", "#b2182b"]
plt.rcParams.update({"font.sans-serif": ["Microsoft YaHei", "SimHei", "DejaVu Sans"], "axes.unicode_minus": False})


def save_json(path: Path, data: dict) -> None:
    """保存可复核的参数和统计结果。"""
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")


def bin_ids(values: np.ndarray, low: float, high: float, count: int) -> np.ndarray:
    """按指定取值范围把指数像元分配到固定直方图箱，返回每个像元的箱编号。"""
    return np.clip(((np.asarray(values, dtype=np.float64) - low) / (high - low) * count).astype(np.int64), 0, count - 1)


def rank_values(values: np.ndarray, histogram: np.ndarray, limits: tuple) -> np.ndarray:
    """按全田直方图计算箱中点百分位秩，范围为 0–1。"""
    ids = bin_ids(values, *limits, len(histogram))
    cumulative = np.cumsum(histogram, dtype=np.int64)
    return (cumulative[ids] - 0.5 * histogram[ids]) / histogram.sum()


def histogram_quantile(histogram: np.ndarray, limits: tuple, q: float) -> float:
    """用累计直方图定位分位数所在箱，并以箱中心近似该分位数。"""
    pos = np.searchsorted(np.cumsum(histogram), q * histogram.sum(), side="left")
    return float(limits[0] + (pos + 0.5) / len(histogram) * (limits[1] - limits[0]))


def valid_values(src, array: np.ndarray, window=None) -> np.ndarray:
    """按有限值、NoData 和指定掩膜筛出可参与统计的像元。"""
    return (src.read_masks(1, window=window) > 0) & np.isfinite(array) & (array != NODATA)


def fdr_bh(pvalues: np.ndarray) -> np.ndarray:
    """按 Benjamini–Hochberg 方法调整有效检验。"""
    out = np.full(len(pvalues), np.nan)
    use = np.flatnonzero(np.isfinite(pvalues))
    order = use[np.argsort(pvalues[use])]
    adjusted = pvalues[order] * len(order) / np.arange(1, len(order) + 1)
    out[order] = np.minimum(1, np.minimum.accumulate(adjusted[::-1])[::-1])
    return out


def weights_for_grid(frame: pd.DataFrame, queen: bool = False) -> np.ndarray:
    """按规则网格建立邻接，保留无邻居网格。"""
    lookup = {(int(r.grid_row), int(r.grid_col)): i for i, r in enumerate(frame.itertuples())}
    w = np.zeros((len(frame), len(frame)), dtype=np.float64)
    offsets = [(dr, dc) for dr in (-1, 0, 1) for dc in (-1, 0, 1)
               if (dr or dc) and (queen or abs(dr) + abs(dc) == 1)]
    for (row, col), i in lookup.items():
        for dr, dc in offsets:
            j = lookup.get((row + dr, col + dc))
            if j is not None:
                w[i, j] = 1
    degree = w.sum(axis=1)
    np.divide(w, degree[:, None], out=w, where=degree[:, None] > 0)
    return w


def moran_statistics(values: np.ndarray, w: np.ndarray, permutations: int, seed: int) -> dict:
    """计算全局 Moran 和条件置换局部 Moran。"""
    n = len(values)
    z = (values - np.mean(values)) / np.std(values)
    if not np.isfinite(z).all():
        raise ValueError("区域数值没有有效变异，无法计算空间统计。")
    s0 = w.sum()
    local = z * (w @ z)
    observed = float(local.sum() / s0)
    expected = -1 / (n - 1)
    rng = np.random.default_rng(seed)
    extreme = 0
    for start in range(0, permutations, 256):
        size = min(256, permutations - start)
        shuffled = np.array([rng.permutation(z) for _ in range(size)])
        simulated = np.sum(shuffled * (shuffled @ w.T), axis=1) / s0
        extreme += int(np.count_nonzero(np.abs(simulated - expected) >= abs(observed - expected) - 1e-12))
    p = np.full(n, np.nan)
    for i in range(n):
        degree = int(np.count_nonzero(w[i]))
        if degree == 0:
            continue
        # 每次从除本格以外的位置无放回抽取邻居，固定本格数值。
        samples = rng.integers(0, n - 1, size=(permutations, degree))
        if degree > 1:
            duplicated = np.any(np.diff(np.sort(samples, axis=1), axis=1) == 0, axis=1)
            while duplicated.any():
                samples[duplicated] = rng.integers(0, n - 1, size=(int(duplicated.sum()), degree))
                duplicated = np.any(np.diff(np.sort(samples, axis=1), axis=1) == 0, axis=1)
        samples += samples >= i
        simulated = z[i] * z[samples].mean(axis=1)
        local_expected = -z[i] ** 2 / (n - 1)
        p[i] = (1 + np.count_nonzero(np.abs(simulated - local_expected) >= abs(local[i] - local_expected) - 1e-12)) / (permutations + 1)
    q = fdr_bh(p)
    lag = w @ z
    codes = np.zeros(n, dtype=np.uint8)
    significant = q <= 0.05
    codes[significant & (z >= 0) & (lag >= 0)] = 1
    codes[significant & (z < 0) & (lag < 0)] = 2
    codes[significant & (z >= 0) & (lag < 0)] = 3
    codes[significant & (z < 0) & (lag >= 0)] = 4
    return {"global_i": observed, "expected_i": expected, "global_p": (extreme + 1) / (permutations + 1),
            "islands": int(np.count_nonzero(w.sum(axis=1) == 0)), "local_i": local, "local_p": p,
            "local_q": q, "local_class": codes, "z": z, "lag_z": lag}


def supplement_flights(csv_path: Path, out: Path) -> tuple[pd.DataFrame, float, float]:
    """保留主航带分类，单独识别未分类的连续直飞段。"""
    frame = pd.read_csv(csv_path, dtype={"group_id": str})
    east = frame.easting_utm33n.to_numpy()
    north = frame.northing_utm33n.to_numpy()
    headings = np.degrees(np.arctan2(np.diff(east), np.diff(north))) % 180
    axis = float(np.median(headings))
    frame["track_class"] = np.where(frame.flight_line.notna(), "main", "transition_or_unresolved")
    frame["track_label"] = [f"主航带{int(x) + 1}" if pd.notna(x) else "转弯或待核查" for x in frame.flight_line]
    centres = frame.dropna(subset=["flight_line"]).groupby("flight_line", sort=True).cross_track_m.median().to_numpy()
    spacing = float(np.median(np.abs(np.diff(centres))))
    segments = []
    group = []
    times = pd.to_datetime(frame.datetime)
    for i in range(len(frame)):
        unassigned = pd.isna(frame.at[i, "flight_line"])
        join = bool(group) and i == group[-1] + 1 and (times.iloc[i] - times.iloc[group[-1]]).total_seconds() <= 10
        if join:
            join = np.hypot(east[i] - east[group[-1]], north[i] - north[group[-1]]) < 60
        if not unassigned or (group and not join):
            if group:
                segments.append(group)
                group = []
        if unassigned:
            group.append(i)
    if group:
        segments.append(group)
    additions = 0
    for members in segments:
        if len(members) < 5:
            continue
        xy = np.column_stack((east[members], north[members]))
        centred = xy - xy.mean(axis=0)
        _, _, vh = np.linalg.svd(centred, full_matrices=False)
        across = centred @ vh[1]
        if np.std(across) <= 3:
            additions += 1
            frame.loc[members, "track_class"] = "supplementary_straight"
            frame.loc[members, "track_label"] = f"补充直飞段{additions}"
    frame.to_csv(out, index=False, encoding="utf-8-sig")
    return frame, axis, spacing


def aggregate_regions(index_dir: Path, grid_m: float, bins: int) -> tuple:
    """逐格统计原始指数，所有统计共用三指数有效掩膜。"""
    sources = {name: rasterio.open(index_dir / f"winterbarley_{name}.tif") for name in INDEX_LIMITS}
    reference = sources["ndre"]
    key = (reference.shape, reference.transform, reference.crs)
    if any((s.shape, s.transform, s.crs) != key for s in sources.values()):
        raise ValueError("三指数网格不一致，不能直接比较。")
    if reference.crs is None or not reference.crs.is_projected or reference.crs.linear_units != "metre":
        raise ValueError("分析需要以米为单位的投影坐标系。")
    if reference.transform.b or reference.transform.d:
        raise ValueError("当前网格汇总不支持旋转栅格。")
    bw = max(1, round(grid_m / abs(reference.transform.a)))
    bh = max(1, round(grid_m / abs(reference.transform.e)))
    nrows, ncols = math.ceil(reference.height / bh), math.ceil(reference.width / bw)
    histograms = {name: np.zeros(bins, dtype=np.int64) for name in INDEX_LIMITS}
    records = []
    pixel_area = abs(reference.transform.a * reference.transform.e)
    for row in range(nrows):
        for col in range(ncols):
            win = Window(col * bw, row * bh, min(bw, reference.width - col * bw), min(bh, reference.height - row * bh))
            arrays = {name: s.read(1, window=win) for name, s in sources.items()}
            valid = np.ones(next(iter(arrays.values())).shape, dtype=bool)
            for name, values in arrays.items():
                valid &= valid_values(sources[name], values, win)
                low, high = INDEX_LIMITS[name]
                valid &= (values >= low) & (values <= high)
            count = int(valid.sum())
            if not count:
                continue
            x, y = reference.transform * (col * bw + bw / 2, row * bh + bh / 2)
            item = {"region_id": row * ncols + col, "grid_row": row, "grid_col": col,
                    "center_easting_m": x, "center_northing_m": y, "valid_pixels": count,
                    "valid_area_m2": count * pixel_area, "coverage_fraction": count / (bw * bh)}
            for name, values in arrays.items():
                chosen = values[valid].astype(np.float64)
                histograms[name] += np.bincount(bin_ids(chosen, *INDEX_LIMITS[name], bins), minlength=bins)
                item[f"{name}_median"] = float(np.median(chosen))
                item[f"{name}_mean"] = float(chosen.mean())
                item[f"{name}_std"] = float(chosen.std())
            records.append(item)
        if row % 10 == 0:
            print(f"区域统计：{row + 1}/{nrows} 行", flush=True)
    info = {"width": reference.width, "height": reference.height, "crs": reference.crs.to_string(),
            "transform": list(reference.transform)[:6], "grid_transform": list(reference.transform * Affine.scale(bw, bh))[:6],
            "grid_rows": nrows, "grid_cols": ncols, "grid_pixels_width": bw, "grid_pixels_height": bh,
            "actual_grid_width_m": bw * abs(reference.transform.a), "actual_grid_height_m": bh * abs(reference.transform.e),
            "pixel_area_m2": pixel_area}
    for source in sources.values():
        source.close()
    return pd.DataFrame(records), histograms, info


def write_pixel_products(index_dir: Path, out: Path, histograms: dict, info: dict) -> pd.DataFrame:
    """按原网格输出有方向偏离、双侧强度与相对等级。"""
    sources = {name: rasterio.open(index_dir / f"winterbarley_{name}.tif") for name in INDEX_LIMITS}
    src = sources["ndre"]
    profile = src.profile.copy()
    profile.update(count=1, dtype="float32", nodata=NODATA, compress="deflate", predictor=3,
                   tiled=True, blockxsize=512, blockysize=512, BIGTIFF="IF_SAFER")
    signed = rasterio.open(out / "ndre_signed_rank_deviation.tif", "w", **profile)
    strength = rasterio.open(out / "ndre_two_sided_rank_deviation.tif", "w", **profile)
    profile.update(dtype="uint8", nodata=0, predictor=2)
    classes = rasterio.open(out / "ndre_relative_5class.tif", "w", **profile)
    counts = np.zeros(6, dtype=np.int64)
    for _, win in src.block_windows(1):
        arrays = {name: s.read(1, window=win) for name, s in sources.items()}
        valid = np.ones(arrays["ndre"].shape, dtype=bool)
        for name, values in arrays.items():
            valid &= valid_values(sources[name], values, win)
            low, high = INDEX_LIMITS[name]
            valid &= (values >= low) & (values <= high)
        ds = np.full(valid.shape, NODATA, dtype=np.float32)
        aa = ds.copy()
        cc = np.zeros(valid.shape, dtype=np.uint8)
        if valid.any():
            ranks = rank_values(arrays["ndre"][valid], histograms["ndre"], INDEX_LIMITS["ndre"])
            ds[valid] = 2 * ranks - 1
            aa[valid] = np.abs(2 * ranks - 1)
            cc[valid] = np.searchsorted([0.1, 0.2, 0.8, 0.9], ranks, side="right") + 1
            counts += np.bincount(cc[valid], minlength=6)
        signed.write(ds, 1, window=win)
        strength.write(aa, 1, window=win)
        classes.write(cc, 1, window=win)
    for dst in (signed, strength, classes):
        dst.update_tags(meaning="田内相对红边异常；不是缺氮、氮过量或生理胁迫真值", source_version="已有指数，未进行航带均值归一化")
        dst.close()
    for source in sources.values():
        source.close()
    return pd.DataFrame([{"class_code": i, "label": LABELS[i-1], "valid_pixels": int(counts[i]),
                          "area_m2": counts[i] * info["pixel_area_m2"], "area_ha": counts[i] * info["pixel_area_m2"] / 10000,
                          "share_percent": counts[i] / counts.sum() * 100} for i in range(1, 6)])


def read_small(path: Path, band: int = 1, resolution: float = 1) -> tuple:
    """只为诊断和显示生成约一米的平均值。"""
    with rasterio.open(path) as src:
        h = max(1, round(src.height * abs(src.transform.e) / resolution))
        w = max(1, round(src.width * abs(src.transform.a) / resolution))
        array = src.read(band, out_shape=(h, w), resampling=Resampling.average, masked=True).filled(np.nan)
        transform = src.transform * Affine.scale(src.width / w, src.height / h)
        return array, transform


def diagnose_stripes(index_dir: Path, flights: pd.DataFrame, axis: float,
                     spacing: float, out: Path) -> tuple:
    """检查方向性与周期线索，不据此直接改变反射率。"""
    theta = np.radians(axis)
    origin = np.array([flights.easting_utm33n.mean(), flights.northing_utm33n.mean()])
    profile_records, summaries = [], []
    fig, axes = plt.subplots(2, 2, figsize=(12, 9), constrained_layout=True)
    for name, ax in zip(("ndre", "evi2"), axes[0]):
        array, transform = read_small(index_dir / f"winterbarley_{name}.tif")
        rr, cc = np.indices(array.shape)
        east = transform.c + (cc + 0.5) * transform.a - origin[0]
        north = transform.f + (rr + 0.5) * transform.e - origin[1]
        s = east * np.sin(theta) + north * np.cos(theta)
        t = east * np.cos(theta) - north * np.sin(theta)
        valid = np.isfinite(array) & (array != NODATA)
        plot = np.ma.masked_invalid(array)
        limits = np.nanpercentile(array[valid], [2, 98])
        ax.imshow(plot, extent=(transform.c, transform.c + array.shape[1] * transform.a,
                               transform.f + array.shape[0] * transform.e, transform.f),
                  cmap="YlGn", vmin=limits[0], vmax=limits[1])
        for label, group in flights.groupby("track_label", sort=False):
            if group.track_class.iloc[0] == "transition_or_unresolved":
                continue
            ax.plot(group.easting_utm33n, group.northing_utm33n,
                    color="#cc3333" if "主" in label else "#253494", linewidth=0.65, alpha=0.8)
        ax.set_title(f"{name.upper()} 与重建航迹叠加（P2–P98 显示）")
        ax.set_xlabel("东坐标 / m")
        ax.set_ylabel("北坐标 / m")
        cuts = np.quantile(s[valid], [0, 1/3, 2/3, 1])
        profile_ax = axes[1, 0 if name == "ndre" else 1]
        for section in range(3):
            select = valid & (s >= cuts[section]) & (s <= cuts[section + 1])
            bins = np.floor(t[select]).astype(int)
            vals = array[select]
            centres, means, numbers = [], [], []
            for k in np.unique(bins):
                chosen = vals[bins == k]
                centres.append(k + 0.5)
                means.append(float(np.median(chosen)))
                numbers.append(len(chosen))
            centres, means, numbers = np.array(centres), np.array(means), np.array(numbers)
            usable = numbers >= max(15, numbers.max() * 0.3)
            centres, means, numbers = centres[usable], means[usable], numbers[usable]
            for tt, value, number in zip(centres, means, numbers):
                profile_records.append({"index": name, "along_section": section + 1, "cross_position_m": tt,
                                        "median_value": value, "valid_approximately_1m_cells": int(number)})
            profile_ax.plot(centres, means, label=f"沿航向分段 {section+1}", linewidth=1)
            if len(centres) < 40:
                continue
            # 仅在连续支撑最长的区间计算频谱，避免补造较大的空缺。
            breaks = np.flatnonzero(np.diff(centres) > 1.5) + 1
            runs = np.split(np.arange(len(centres)), breaks)
            run = max(runs, key=len)
            if len(run) < 40:
                continue
            yy = signal.detrend(means[run], type="linear")
            frequency, power = signal.periodogram(yy, fs=1.0, window="hann", detrend=False)
            period = np.divide(1, frequency, out=np.full_like(frequency, np.inf), where=frequency > 0)
            band = (period >= 10) & (period <= 120)
            near = band & (period >= spacing * 0.8) & (period <= spacing * 1.2)
            peak = np.flatnonzero(band)[np.argmax(power[band])]
            summaries.append({"index": name, "along_section": section+1, "profile_span_m": len(run),
                              "dominant_period_10_120m": float(period[peak]),
                              "power_fraction_near_flight_spacing": float(power[near].sum() / max(power[band].sum(), 1e-30)),
                              "profile_peak_to_peak": float(np.ptp(means[run])),
                              "interpretation": "周期对应仅是航带关联线索，不确认伪影成因"})
        profile_ax.set_title(f"{name.upper()} 横跨航线的约 1 m 剖面")
        profile_ax.set_xlabel("距参考原点的横向位置 / m")
        profile_ax.set_ylabel("指数中位数")
        profile_ax.legend(fontsize=8)
        profile_ax.grid(alpha=0.2)
    fig.suptitle("航带条纹诊断  航线关联不等于成因确认", fontsize=14)
    fig.savefig(out / "figures/flight_stripe_diagnosis.png", dpi=190)
    plt.close(fig)
    pd.DataFrame(profile_records).to_csv(out / "tables/stripe_cross_profiles.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame(summaries).to_csv(out / "tables/stripe_period_summary.csv", index=False, encoding="utf-8-sig")
    return summaries, {"origin_easting": float(origin[0]), "origin_northing": float(origin[1]),
                       "profile_resolution_m": 1, "flight_axis_deg": axis, "flight_spacing_m": spacing,
                       "radiometric_correction_applied": False,
                       "reason": "尚无同地物重叠区成对数值及其独立验证，不实施整航带均值拉齐"}


def grid_array(frame: pd.DataFrame, column: str, info: dict) -> np.ndarray:
    """按网格行列把逐格统计字段还原为二维数组，供空间绘图和栅格化分析使用。"""
    out = np.full((info["grid_rows"], info["grid_cols"]), np.nan)
    out[frame.grid_row.to_numpy(dtype=int), frame.grid_col.to_numpy(dtype=int)] = frame[column]
    return out


def draw_grid(ax, array: np.ndarray, info: dict, **kwargs):
    """在统一田块范围内绘制二维网格结果，并套用指定色标和图面标注。"""
    tr = Affine(*info["grid_transform"])
    return ax.imshow(np.ma.masked_invalid(array), extent=(tr.c, tr.c + array.shape[1]*tr.a,
                     tr.f + array.shape[0]*tr.e, tr.f), interpolation="nearest", **kwargs)


def make_maps(frame: pd.DataFrame, eligible: pd.DataFrame, info: dict, out: Path) -> None:
    """组合NDRE双侧异常、空间聚集和条纹诊断结果，生成报告用地图与对照图。"""
    fig, axes = plt.subplots(1, 3, figsize=(13, 7.5), constrained_layout=True)
    cols = [("ndre_median", "NDRE 网格中位数", "YlGn", None),
            ("signed_deviation", "有方向偏离 D（低端为负）", "RdBu_r", (-1, 1)),
            ("two_sided_deviation", "双侧偏离 A（排名强度）", "magma", (0, 1))]
    for ax, (column, title, cmap, limits) in zip(axes, cols):
        kw = {} if limits is None else {"vmin": limits[0], "vmax": limits[1]}
        image = draw_grid(ax, grid_array(frame, column, info), info, cmap=cmap, **kw)
        ax.set_title(title, fontsize=11)
        ax.set_xlabel("东坐标 / m")
        fig.colorbar(image, ax=ax, shrink=0.62)
    axes[0].set_ylabel("北坐标 / m")
    fig.suptitle("田内红边相对差异  中位排名不是健康或足氮标准", fontsize=13)
    fig.savefig(out / "figures/ndre_relative_deviation_maps.png", dpi=210, bbox_inches="tight")
    plt.close(fig)

    fig, axes = plt.subplots(1, 3, figsize=(14, 7.5), constrained_layout=True)
    image = draw_grid(axes[0], grid_array(frame, "coverage_fraction", info), info, cmap="viridis", vmin=0, vmax=1)
    axes[0].set_title("网格有效覆盖", fontsize=11)
    fig.colorbar(image, ax=axes[0], shrink=0.65)
    cmap = ListedColormap(["#dedede", "#b2182b", "#2166ac", "#ef8a62", "#67a9cf"])
    image = draw_grid(axes[1], grid_array(eligible, "lisa_class", info), info, cmap=cmap,
                      norm=BoundaryNorm(np.arange(-0.5, 5.5), 5))
    axes[1].set_title("局部 Moran 四邻接", fontsize=11)
    cb = fig.colorbar(image, ax=axes[1], shrink=0.65, ticks=range(5))
    cb.ax.set_yticklabels(["未显著", "高—高", "低—低", "高—低", "低—高"])
    image = draw_grid(axes[2], grid_array(frame, "relative_class", info), info,
                      cmap=ListedColormap(COLORS), norm=BoundaryNorm(np.arange(0.5, 6.5), 5))
    axes[2].set_title("NDRE 田内相对等级", fontsize=11)
    cb = fig.colorbar(image, ax=axes[2], shrink=0.65, ticks=range(1, 6))
    cb.ax.set_yticklabels(LABELS, fontsize=9)
    for ax in axes:
        ax.set_xlabel("东坐标 / m")
    axes[0].set_ylabel("北坐标 / m")
    fig.savefig(out / "figures/coverage_lisa_relative_classes.png", dpi=210, bbox_inches="tight")
    plt.close(fig)

    fig, axes = plt.subplots(1, 2, figsize=(11, 4.6), constrained_layout=True)
    axes[0].scatter(eligible.ndre_median, eligible.evi2_median, c=eligible.signed_deviation,
                    cmap="RdBu_r", vmin=-1, vmax=1, s=24, alpha=0.85)
    axes[0].set_xlabel("NDRE 网格中位数")
    axes[0].set_ylabel("EVI2 网格中位数")
    axes[0].set_title("EVI2 辅助对照  不作为氮素真值")
    axes[1].scatter(eligible.boundary_distance_m, eligible.signed_deviation, s=22, alpha=0.7)
    axes[1].axhline(0, color="grey", linewidth=0.7)
    axes[1].set_xlabel("网格中心距田界 / m")
    axes[1].set_ylabel("NDRE 有方向偏离 D")
    axes[1].set_title("边界距离单独分析  不乘入风险公式")
    fig.savefig(out / "figures/evi2_boundary_comparison.png", dpi=210)
    plt.close(fig)


def export_vectors(frame: pd.DataFrame, field, info: dict, out: Path) -> None:
    """把逐格风险和诊断字段写入空间矢量文件，保留坐标系及可追溯属性。"""
    tr = Affine(*info["grid_transform"])
    transformer = Transformer.from_crs(info["crs"], 4326, always_xy=True).transform
    features = []
    columns = ["region_id", "valid_area_m2", "coverage_fraction", "eligible", "ndre_median", "evi2_median",
               "signed_deviation", "two_sided_deviation", "ndre_raw_difference", "ndre_robust_z", "relative_class",
               "lisa_class", "local_p", "local_q", "patch_id", "boundary_distance_m", "auxiliary_pattern"]
    for _, row in frame.iterrows():
        x0, y0 = tr * (int(row.grid_col), int(row.grid_row))
        x1, y1 = tr * (int(row.grid_col)+1, int(row.grid_row)+1)
        geom = box(min(x0,x1), min(y0,y1), max(x0,x1), max(y0,y1)).intersection(field)
        if geom.is_empty:
            continue
        properties = {}
        for column in columns:
            value = row[column]
            if pd.isna(value):
                value = None
            elif isinstance(value, np.generic):
                value = value.item()
            properties[column] = value
        features.append({"type": "Feature", "geometry": mapping(transform_geometry(transformer, geom)), "properties": properties})
    save_json(out / "vectors/nitrogen_risk_candidate_grids.geojson", {"type": "FeatureCollection", "features": features})


def patches_and_sensitivity(frame: pd.DataFrame, info: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    """阈值为经验设置，斑块面积按有效像元计算。"""
    shape = (info["grid_rows"], info["grid_cols"])
    frame["patch_id"] = 0
    patches, sensitivity = [], []
    eligible = frame.eligible.to_numpy()
    patch_offset = 0
    for side, sign in (("low", -1), ("high", 1)):
        for threshold in (0.6, 0.8, 0.9):
            for minimum_z in (0.0, 1.0):
                selected = eligible & (sign * frame.signed_deviation.to_numpy() >= threshold)
                selected &= sign * frame.ndre_robust_z.to_numpy() >= minimum_z
                sensitivity.append({"side": side, "rank_deviation_threshold": threshold,
                                    "minimum_robust_deviation": minimum_z, "grid_count": int(selected.sum()),
                                    "valid_area_m2": float(frame.loc[selected, "valid_area_m2"].sum())})
        selected = eligible & (sign * frame.signed_deviation.to_numpy() >= 0.8)
        array = np.zeros(shape, dtype=np.uint8)
        array[frame.loc[selected, "grid_row"].astype(int), frame.loc[selected, "grid_col"].astype(int)] = 1
        labels, count = ndimage.label(array, structure=ndimage.generate_binary_structure(2, 1))
        for i in range(1, count+1):
            take = selected & (labels[frame.grid_row.astype(int), frame.grid_col.astype(int)] == i)
            patch_offset += 1
            frame.loc[take, "patch_id"] = patch_offset
            sub = frame[take]
            patches.append({"patch_id": patch_offset, "side": side, "grid_count": len(sub),
                            "valid_area_m2": float(sub.valid_area_m2.sum()), "mean_ndre": float(sub.ndre_median.mean()),
                            "mean_evi2": float(sub.evi2_median.mean()), "median_boundary_distance_m": float(sub.boundary_distance_m.median()),
                            "mean_rank_deviation": float(sub.two_sided_deviation.mean()),
                            "raw_deviation_supported_grids": int((sign * sub.ndre_robust_z >= 1).sum())})
    return pd.DataFrame(patches), pd.DataFrame(sensitivity)


def main() -> None:
    """读取指数、网格和航带资料，计算百分位、双侧异常、空间聚集与敏感性结果，最后导出表格、图件和空间文件。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, default=ROOT)
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--grid-m", type=float, default=20)
    parser.add_argument("--minimum-coverage", type=float, default=0.8)
    parser.add_argument("--bins", type=int, default=100_000)
    parser.add_argument("--permutations", type=int, default=9999)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    if args.permutations < 999 or args.bins < 1000 or args.grid_m <= 0 or not 0 < args.minimum_coverage <= 1:
        parser.error("请使用正网格尺寸、有效覆盖阈值以及至少 999 次置换和 1000 个箱。")
    root = args.project_root.resolve()
    out = args.output_dir or root / "outputs/nitrogen_risk"
    for folder in ("tables", "figures", "rasters", "vectors"):
        (out / folder).mkdir(parents=True, exist_ok=True)
    index_dir = root / "outputs/indices"
    flight_csv = root / "outputs/reports/flight_path_metadata.csv"
    flights, axis, spacing = supplement_flights(flight_csv, out / "tables/flight_path_reclassified.csv")
    stripe_summary, quality = diagnose_stripes(index_dir, flights, axis, spacing, out)
    frame, histograms, info = aggregate_regions(index_dir, args.grid_m, args.bins)
    frame["eligible"] = frame.coverage_fraction >= args.minimum_coverage
    if frame.eligible.sum() < 20:
        raise ValueError("满足覆盖阈值的网格少于 20 个，请检查输入。")
    for name in ("ndre", "evi2"):
        frame[f"{name}_percentile_rank"] = rank_values(frame[f"{name}_median"].to_numpy(), histograms[name], INDEX_LIMITS[name]) * 100
    frame["signed_deviation"] = frame.ndre_percentile_rank / 50 - 1
    frame["two_sided_deviation"] = frame.signed_deviation.abs()
    frame["relative_class"] = np.searchsorted([10,20,80,90], frame.ndre_percentile_rank, side="right") + 1
    pixel_median = histogram_quantile(histograms["ndre"], INDEX_LIMITS["ndre"], 0.5)
    frame["ndre_raw_difference"] = frame.ndre_median - pixel_median
    baseline = frame.loc[frame.eligible, "ndre_median"].to_numpy()
    robust_center = float(np.median(baseline))
    robust_scale = float(stats.median_abs_deviation(baseline, scale="normal"))
    if robust_scale <= 0:
        raise ValueError("NDRE 网格中位数的 MAD 为零，不计算标准化偏离。")
    frame["ndre_robust_z"] = (frame.ndre_median - robust_center) / robust_scale
    dataset = root.parent / "M3M_WinterBarley_Dataset/M3M_WinterBarley_Dataset"
    boundary = gpd.read_file(dataset / "boundary.gpkg").to_crs(info["crs"])
    field = boundary.geometry.union_all() if hasattr(boundary.geometry, "union_all") else boundary.geometry.unary_union
    frame["boundary_distance_m"] = [field.boundary.distance(Point(x,y)) for x,y in zip(frame.center_easting_m, frame.center_northing_m)]
    frame["auxiliary_pattern"] = "中间排名或非端部网格"
    for low, side in ((True,"低值端"),(False,"高值端")):
        select = frame.ndre_percentile_rank <= 10 if low else frame.ndre_percentile_rank >= 90
        frame.loc[select & (frame.evi2_percentile_rank <= 20), "auxiliary_pattern"] = f"NDRE{side}；EVI2偏低"
        frame.loc[select & (frame.evi2_percentile_rank > 20) & (frame.evi2_percentile_rank < 80), "auxiliary_pattern"] = f"NDRE{side}；EVI2中间"
        frame.loc[select & (frame.evi2_percentile_rank >= 80), "auxiliary_pattern"] = f"NDRE{side}；EVI2偏高"
    frame["lisa_class"] = np.nan
    frame["local_i"] = np.nan
    frame["local_p"] = np.nan
    frame["local_q"] = np.nan
    eligible = frame[frame.eligible].copy()
    spatial = []
    for queen in (False, True):
        w = weights_for_grid(eligible, queen=queen)
        result = moran_statistics(eligible.ndre_median.to_numpy(), w, args.permutations, args.seed + int(queen))
        record = {"weights": "queen_8" if queen else "rook_4", "eligible_grids": len(eligible),
                  "global_moran_i": result["global_i"], "expected_i": result["expected_i"], "permutation_p": result["global_p"],
                  "islands": result["islands"], "permutations": args.permutations,
                  "significant_hh": int((result["local_class"] == 1).sum()), "significant_ll": int((result["local_class"] == 2).sum()),
                  "significant_hl": int((result["local_class"] == 3).sum()), "significant_lh": int((result["local_class"] == 4).sum())}
        spatial.append(record)
        print("空间统计：", record, flush=True)
        if not queen:
            for column, key in (("lisa_class","local_class"),("local_i","local_i"),("local_p","local_p"),("local_q","local_q")):
                frame.loc[eligible.index, column] = result[key]
        else:
            frame.loc[eligible.index, "queen_lisa_class"] = result["local_class"]
    patches, sensitivity = patches_and_sensitivity(frame, info)
    # RGB 文件只作邻近曝光的人工核查索引，不作为配准标签。
    rgb_dir = dataset / "90m_RGBMSP_RTK_Overlap7080/Dataset"
    candidates = frame[frame.eligible & (frame.two_sided_deviation >= 0.8)].copy()
    camera_xy = flights[["easting_utm33n", "northing_utm33n"]].to_numpy()
    for i,row in candidates.iterrows():
        distances = np.linalg.norm(camera_xy - np.array([row.center_easting_m,row.center_northing_m]), axis=1)
        shot = flights.iloc[int(np.argmin(distances))]
        matches = sorted(rgb_dir.glob(f"*_{shot.group_id}_D.JPG"))
        candidates.loc[i,"nearby_rgb_filename"] = matches[0].name if matches else ""
        candidates.loc[i,"camera_to_grid_center_m"] = float(distances.min())
        candidates.loc[i,"rgb_review_status"] = "待人工核查；原始 RGB 未正射配准，不是地面真值"
        candidates.loc[i,"nitrogen_cause_status"] = "未验证；不能确定缺氮或氮过量"
        candidates.loc[i,"stripe_quality_status"] = "存在航带关联待核查；未进行数值校正"
    pixel_areas = write_pixel_products(index_dir, out / "rasters", histograms, info)
    if pixel_areas.valid_pixels.sum() != int(frame.valid_pixels.sum()):
        raise RuntimeError("像元产品与网格统计的有效像元数不一致。")
    frame.to_csv(out / "tables/nitrogen_region_statistics.csv", index=False, encoding="utf-8-sig")
    candidates.to_csv(out / "tables/candidate_review_list.csv", index=False, encoding="utf-8-sig")
    patches.to_csv(out / "tables/candidate_patch_statistics.csv", index=False, encoding="utf-8-sig")
    sensitivity.to_csv(out / "tables/threshold_sensitivity.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame(spatial).to_csv(out / "tables/spatial_autocorrelation.csv", index=False, encoding="utf-8-sig")
    pixel_areas.to_csv(out / "tables/pixel_relative_class_areas.csv", index=False, encoding="utf-8-sig")
    eligible = frame[frame.eligible].copy()
    make_maps(frame, eligible, info, out)
    export_vectors(frame, field, info, out)
    tr = Affine(*info["grid_transform"])
    with rasterio.open(out / "rasters/ndre_local_moran_20m.tif", "w", driver="GTiff", height=info["grid_rows"],
                       width=info["grid_cols"], count=1, dtype="int16", crs=info["crs"], transform=tr, nodata=-1,
                       compress="deflate") as dst:
        array = grid_array(eligible,"lisa_class",info)
        dst.write(np.where(np.isfinite(array),array,-1).astype(np.int16),1)
        dst.update_tags(classes="-1=未检验；0=不显著；1=高高；2=低低；3=高低；4=低高", inference="BH q<=0.05；空间聚集不是氮胁迫真值")
    summary = {"created": datetime.now().isoformat(timespec="seconds"), "source_version": "已有指数；未进行航带数值校正",
               "interpretation": "NDRE双侧相对异常与氮素营养风险候选区；无实测氮素标签，不确认缺氮或氮过量",
               "parameters": {"grid_m":args.grid_m,"minimum_coverage":args.minimum_coverage,"histogram_bins":args.bins,
                              "permutations":args.permutations,"seed":args.seed,"fdr_alpha":0.05,"candidate_abs_rank_threshold":0.8},
               "grid": info, "valid_pixels": int(frame.valid_pixels.sum()), "valid_area_m2": float(frame.valid_area_m2.sum()),
               "occupied_grids": len(frame), "eligible_grids": len(eligible), "excluded_low_coverage_grids": int((~frame.eligible).sum()),
               "ndre_pixel_median_approx":pixel_median, "ndre_grid_robust_center":robust_center,"ndre_grid_robust_scale":robust_scale,
               "ndre_grid_median_range":[float(eligible.ndre_median.min()),float(eligible.ndre_median.max())],
               "evi2_grid_median_range":[float(eligible.evi2_median.min()),float(eligible.evi2_median.max())],
               "candidate_grids":len(candidates),"low_tail_candidate_grids":int((candidates.signed_deviation<0).sum()),
               "high_tail_candidate_grids":int((candidates.signed_deviation>0).sum()),
               "candidate_valid_area_m2":float(candidates.valid_area_m2.sum()), "patch_count":len(patches),
               "ndre_evi2_grid_spearman":float(stats.spearmanr(eligible.ndre_median,eligible.evi2_median).statistic),
               "boundary_signed_deviation_spearman":float(stats.spearmanr(eligible.boundary_distance_m,eligible.signed_deviation).statistic),
               "spatial":spatial,"flight_quality":quality,"stripe_period_summary":stripe_summary,
               "pixel_relative_classes":pixel_areas.to_dict(orient="records"),
               "field_reference":"全田经验分布，不是已知健康或足氮对照",
               "rank_caveat":"百分位端部按排名产生；双侧偏离不是生理胁迫程度或概率；应同时查看原始差值与MAD偏离",
               "rgb_status":"有309张原始RGB及辅助照片；未找到可用的独立RGB正射；仅列附近曝光供人工核查",
               "sources":[{"path":str(index_dir / f"winterbarley_{name}.tif"),"size":(index_dir / f"winterbarley_{name}.tif").stat().st_size,
                           "mtime_ns":(index_dir / f"winterbarley_{name}.tif").stat().st_mtime_ns} for name in INDEX_LIMITS],
               "script_sha256":hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
    save_json(out / "analysis_summary.json", summary)
    (out / "README.md").write_text(
        "# 氮素营养风险候选区分析\n\n"
        "输入沿用已有的三幅共同网格指数。D=2R−1，A=|D|，R为全田共同有效像元的NDRE直方图中点秩。\n\n"
        "低值端与高值端仅表示田内排名，不能认定缺氮、氮过量或健康。A≥0.8按排名通常覆盖两端约20%的像元；"
        "不是20%的田块已经受到胁迫。区域网格使用约20米、有效覆盖≥80%；精确网格中位数供空间统计。\n\n"
        "局部Moran采用固定本格值、从其他位置无放回重排邻居的条件置换；以相对条件期望的绝对距离统计双侧p值，"
        "再进行BH调整。主结果为四邻接，八邻接为敏感性对照；孤岛保留为未检验。\n\n"
        "条纹部分仅提供方向、剖面和频谱线索；未做航带均值拉齐或辐射数值校正。"
        "RGB索引仅表示邻近曝光，尚未形成自动语义掩膜或实测验证。\n\n"
        "复现：项目根目录运行 `.venv\\Scripts\\python.exe scripts/risk_assessment/analyze_nitrogen_risk.py`。"
        "依赖：numpy、pandas、scipy、rasterio、pyproj、geopandas、shapely、matplotlib。\n\n"
        "tables 保存可复核统计，rasters 保存原网格分数及20米空间统计图，figures 为报告图。"
        "vectors 的GeoJSON使用EPSG:4326，包含全部有有效像元的网格；筛选 eligible=true 且 patch_id>0 即为主阈值候选区。\n",
        encoding="utf-8")
    print(json.dumps({k:summary[k] for k in ("valid_pixels","occupied_grids","eligible_grids","candidate_grids","patch_count")},ensure_ascii=False),flush=True)
    print(f"完成：{out}",flush=True)


if __name__ == "__main__":
    main()
