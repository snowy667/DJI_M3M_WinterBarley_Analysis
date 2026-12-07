"""Compare the spatial allocation of equal-total prescriptions.

Reuses the prescription engine and original grid/interpolation weights. This
script creates analysis tables, GIS data and scientific figures, not reports.
"""
from dataclasses import replace
from pathlib import Path
import argparse
import hashlib
import json
import sys

import geopandas as gpd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import BoundaryNorm, Normalize
from matplotlib.cm import ScalarMappable
import numpy as np
import pandas as pd
from scipy.stats import rankdata

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from m3m.prescription import PrescriptionParameters, neighbor_matrix, calculate_prescription
try:
    from .build_nitrogen_prescription import load_grid, map_format
except ImportError:
    from build_nitrogen_prescription import load_grid, map_format


def upper_set(rates, area, quantile=0.9, decimals=8):
    """Inverse area-weighted empirical CDF; retain every threshold tie."""
    rounded = np.round(np.asarray(rates, dtype=float), decimals)
    area = np.asarray(area, dtype=float)
    order = np.argsort(rounded, kind="stable")
    cumulative = np.cumsum(area[order])
    index = np.searchsorted(cumulative, quantile*area.sum(), side="left")
    threshold = float(rounded[order[min(index, len(order)-1)]])
    return rounded >= threshold, threshold


def spatial_metrics(reference, candidate, area, reference_set, candidate_set,
                    decimals=8):
    """逐方案计算施氮率差异、秩相关及高施氮区域重合度，面积指标使用田内实际面积。"""
    reference = np.asarray(reference, dtype=float)
    candidate = np.asarray(candidate, dtype=float)
    area = np.asarray(area, dtype=float)
    if not (len(reference) == len(candidate) == len(area)) or (area <= 0).any():
        raise ValueError("Aligned rates and positive physical areas are required")
    r0 = rankdata(np.round(reference, decimals), method="average")
    rs = rankdata(np.round(candidate, decimals), method="average")
    rho = float(np.corrcoef(r0, rs)[0, 1]) if r0.std() and rs.std() else None
    difference = candidate - reference
    intersection = float(area[reference_set & candidate_set].sum())
    union = float(area[reference_set | candidate_set].sum())
    return dict(spearman_rho=rho,
                area_weighted_rmse=float(np.sqrt(np.average(difference**2, weights=area))),
                area_weighted_mae=float(np.average(abs(difference), weights=area)),
                maximum_absolute_rate_difference=float(abs(difference).max()),
                high_rate_intersection_ha=intersection,
                high_rate_union_ha=union,
                high_rate_area_jaccard=intersection/union if union else None)


def figures(grid, metrics, out):
    """绘制逐格施氮率极差和高施氮区域入选频次图，展示多组情景的空间稳定性。"""
    plt.rcParams.update({"font.sans-serif": ["Microsoft YaHei"], "axes.unicode_minus": False})
    field = gpd.GeoDataFrame(geometry=[grid.geometry.union_all()], crs=grid.crs)
    fig, axs = plt.subplots(1, 2, figsize=(8.8, 7.0), constrained_layout=True)
    norm = Normalize(vmin=0, vmax=float(grid.rate_range_kg_n_ha.max()))
    grid.plot(ax=axs[0], column="rate_range_kg_n_ha", cmap="YlOrRd", norm=norm,
              edgecolor="white", linewidth=.2)
    cb = fig.colorbar(ScalarMappable(norm=norm, cmap="YlOrRd"), ax=axs[0], shrink=.65, pad=.025)
    cb.set_label("六组施氮率极差 / kg N/ha", fontsize=9)
    axs[0].set_title("施氮率幅度的参数敏感性", fontsize=12)
    n = len(metrics)
    cmap = plt.get_cmap("YlGnBu", n+1)
    count_norm = BoundaryNorm(np.arange(-.5, n+1.5), cmap.N)
    grid.plot(ax=axs[1], column="high_rate_frequency", cmap=cmap, norm=count_norm,
              edgecolor="white", linewidth=.2)
    cb = fig.colorbar(ScalarMappable(norm=count_norm, cmap=cmap), ax=axs[1],
                      shrink=.65, pad=.025, ticks=range(n+1))
    cb.set_label("进入本情景高施氮区的次数 / 6", fontsize=9)
    axs[1].set_title("高施氮区域位置的重复性", fontsize=12)
    for ax in axs:
        map_format(ax, field)
    fig.savefig(out/"figures/spatial_stability_maps.png", dpi=230)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(7.1, 3.8), constrained_layout=True)
    labels = [f"k={r.response_k:g}\nd={r.maximum_adjustment:g}" for r in metrics.itertuples()]
    ax.bar(range(len(metrics)), metrics.high_rate_area_jaccard*100, color="#538ca9")
    for i, r in enumerate(metrics.itertuples()):
        ax.text(i, r.high_rate_area_jaccard*100+1, f"{r.high_rate_area_jaccard:.1%}", ha="center", fontsize=10)
    ax.set_xticks(range(len(metrics)), labels)
    ax.set_ylim(0, 115)
    ax.set_ylabel("与主情景的高施氮区面积重合 J / %")
    ax.grid(axis="y", alpha=.2)
    fig.savefig(out/"figures/high_rate_overlap.png", dpi=230)
    plt.close(fig)


def main():
    """复用处方计算引擎运行多组总量平衡参数，计算两两空间稳定性指标并导出表格、地图和审计清单。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", type=Path, default=ROOT/"data_notes/scenario.json")
    parser.add_argument("--output", type=Path, default=ROOT/"outputs/prescription/spatial_stability")
    args = parser.parse_args()
    cfg = json.loads(args.scenario.read_text(encoding="utf-8"))
    p = PrescriptionParameters(**cfg["default_parameters"])
    if p.budget_mode != "equal_total" or p.n0_kg_n_ha <= 0:
        raise ValueError("This comparison requires a positive equal-total reference budget")
    settings = cfg.get("spatial_stability", {})
    if settings.get("comparison_mode", "equal_total") != "equal_total":
        raise ValueError("Spatial comparison currently supports equal_total only")
    quantile = settings.get("upper_rate_quantile", .9)
    decimals = settings.get("rate_round_decimals", 8)
    if not 0 < quantile < 1 or isinstance(decimals, bool) or not isinstance(decimals, int) or not 0 <= decimals <= 12:
        raise ValueError("Invalid spatial comparison settings")
    out = args.output
    for name in ("tables", "figures", "vectors"):
        (out/name).mkdir(parents=True, exist_ok=True)
    grid, _ = load_grid()
    prepared = neighbor_matrix(grid)
    reference, reference_summary = calculate_prescription(grid, p, prepared)
    ref_rate = reference.rate_kg_n_ha.to_numpy()
    area = reference.field_area_ha.to_numpy()
    src = reference.eligible.to_numpy(dtype=bool)
    ref_high, ref_threshold = upper_set(ref_rate, area, quantile, decimals)
    records, long, rate_arrays, high_arrays, names = [], [], [], [], []
    for k in cfg["sensitivity"]["response_k"]:
        for d in cfg["sensitivity"]["maximum_adjustment"]:
            params = replace(p, response_k=k, maximum_adjustment=d)
            candidate, summary = calculate_prescription(grid, params, prepared)
            rates = candidate.rate_kg_n_ha.to_numpy()
            high, threshold = upper_set(rates, area, quantile, decimals)
            record = dict(response_k=k, maximum_adjustment=d, budget_mode="equal_total",
                          upper_rate_threshold=threshold,
                          high_rate_grid_count=int(high.sum()),
                          high_rate_area_ha=float(area[high].sum()),
                          high_rate_area_fraction=float(area[high].sum()/area.sum()),
                          lower_capped_sources=summary["sources_at_lower_cap"],
                          upper_capped_sources=summary["sources_at_upper_cap"],
                          n_difference_kg=summary["n_difference_kg"])
            record.update(spatial_metrics(ref_rate, rates, area, ref_high, high, decimals))
            record["source_area_weighted_rmse"] = float(np.sqrt(np.average((rates[src]-ref_rate[src])**2, weights=area[src])))
            record["interpolated_area_weighted_rmse"] = float(np.sqrt(np.average((rates[~src]-ref_rate[~src])**2, weights=area[~src])))
            records.append(record)
            frame = candidate[["region_id", "eligible", "field_area_ha", "rate_kg_n_ha", "adjustment_delta"]].copy()
            frame["response_k"], frame["maximum_adjustment"] = k, d
            frame["reference_rate_kg_n_ha"] = ref_rate
            frame["difference_from_reference"] = rates-ref_rate
            frame["in_upper_rate_set"] = high
            long.append(frame)
            rate_arrays.append(rates)
            high_arrays.append(high)
            names.append(f"k{k:g}_d{d:g}")
    metrics = pd.DataFrame(records)
    rates = np.stack(rate_arrays)
    highs = np.stack(high_arrays)
    result = reference[["region_id", "eligible", "field_area_ha", "rate_kg_n_ha", "geometry"]].copy()
    result["minimum_scenario_rate"] = rates.min(axis=0)
    result["maximum_scenario_rate"] = rates.max(axis=0)
    result["rate_range_kg_n_ha"] = np.ptp(rates, axis=0)
    result["high_rate_frequency"] = highs.sum(axis=0)
    result["high_rate_in_reference"] = ref_high
    metrics.to_csv(out/"tables/spatial_stability_metrics.csv", index=False, encoding="utf-8-sig")
    pd.concat(long, ignore_index=True).to_csv(out/"tables/scenario_grid_rates.csv", index=False, encoding="utf-8-sig")
    result.drop(columns="geometry").to_csv(out/"tables/grid_spatial_stability.csv", index=False, encoding="utf-8-sig")
    pairwise = np.empty((len(highs), len(highs)))
    for i in range(len(highs)):
        for j in range(len(highs)):
            union = area[highs[i] | highs[j]].sum()
            pairwise[i, j] = area[highs[i] & highs[j]].sum()/union
    pd.DataFrame(pairwise, index=names, columns=names).to_csv(out/"tables/pairwise_high_rate_jaccard.csv", encoding="utf-8-sig")
    result.to_file(out/"vectors/spatial_stability.gpkg", layer="stability", driver="GPKG")
    persistent = highs.all(axis=0)
    ever = highs.any(axis=0)
    input_paths = [args.scenario, ROOT/"outputs/risk_zoning/tables/risk_grid_statistics.csv",
                   ROOT/"outputs/risk_zoning/vectors/risk_zones_20m.geojson",
                   ROOT/"src/m3m/prescription.py", Path(__file__)]
    summary = dict(input_sha256={str(path):hashlib.sha256(path.read_bytes()).hexdigest() for path in input_paths},
                   scenario_count=len(metrics), grid_count=len(result),
                   source_grid_count=int(src.sum()), interpolated_grid_count=int((~src).sum()),
                   comparison_budget_mode="equal_total", reference_parameters=p.__dict__,
                   upper_rate_quantile=quantile, quantile_method="inverse area-weighted empirical CDF",
                   rate_round_decimals=decimals, ties="inclusive; average ranks for Spearman",
                   reference_upper_rate_threshold=ref_threshold,
                   reference_upper_rate_count=int(ref_high.sum()),
                   reference_upper_rate_area_ha=float(area[ref_high].sum()),
                   persistent_upper_rate_count=int(persistent.sum()),
                   persistent_upper_rate_area_ha=float(area[persistent].sum()),
                   ever_upper_rate_count=int(ever.sum()), ever_upper_rate_area_ha=float(area[ever].sum()),
                   persistent_fraction_of_ever_area=float(area[persistent].sum()/area[ever].sum()),
                   field_area_ha=float(area.sum()),
                   maximum_scenario_rate_range=float(result.rate_range_kg_n_ha.max()),
                   area_weighted_mean_rate_range=float(np.average(result.rate_range_kg_n_ha, weights=area)),
                   frequency_counts={str(int(k)):int(v) for k,v in result.high_rate_frequency.value_counts().sort_index().items()},
                   frequency_areas_ha={str(int(k)):float(v) for k,v in result.groupby("high_rate_frequency").field_area_ha.sum().items()},
                   min_spearman=float(metrics.spearman_rho.min()), min_jaccard=float(metrics.high_rate_area_jaccard.min()),
                   max_reference_rmse=float(metrics.area_weighted_rmse.max()),
                   checks=dict(all_budget_residuals_within_tolerance=bool((abs(metrics.n_difference_kg)<=p.balance_tolerance_kg_n+1e-12).all()),
                               pairwise_symmetric=bool(np.allclose(pairwise,pairwise.T)),
                               pairwise_diagonal_one=bool(np.allclose(np.diag(pairwise),1)),
                               grid_scenario_rows=len(pd.concat(long))))
    if not all(v for k,v in summary["checks"].items() if isinstance(v,bool)):
        raise RuntimeError("Spatial analysis checks failed")
    (out/"analysis_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    (out/"scenario_resolved.json").write_text(json.dumps(cfg, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    (out/"README.md").write_text("""# 处方空间稳定性

运行项目Python：`.venv/Scripts/python.exe scripts/prescription/analyze_prescription_stability.py`。
固定N0、网格及原始源格邻域权重，比较6组k/d总量平衡情景，以配置主情景为参照。
高施氮区阈值按实际田内面积加权P90计算，阈值并列全部保留；实际面积可超过10%。
Spearman按331格平均秩计算（率保留8位小数识别并列），RMSE和Jaccard均按实际田内面积。
限幅数量只统计243个原合格源，不重复计算88个插值格。

- tables/spatial_stability_metrics.csv：六组情景的指标、面积及限幅数量。
- tables/scenario_grid_rates.csv：6×331=1986条逐格处方计算与参照差值。
- tables/grid_spatial_stability.csv：每格六组率极差及高施氮区入选频次。
- tables/pairwise_high_rate_jaccard.csv：六组情景两两区域面积重合矩阵。
- figures/spatial_stability_maps.png：报告使用的施氮率极差和入选次数图。
- vectors/spatial_stability.gpkg：可回查网格ID的空间结果。
- analysis_summary.json：汇总、方法设置、输入哈希与数值检查。
- scenario_resolved.json：本次参数快照。

报告：项目 outputs/reports 目录中的空间稳定性补充版实验报告，第10—12页。
""", encoding="utf-8")
    figures(result, metrics, out)
    print(metrics.to_string(index=False))
    print(json.dumps(summary, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
