from pathlib import Path
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import rasterio
from scipy.stats import spearmanr

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

try:
    from ._paths import OUTPUTS_DIR
except ImportError:
    from _paths import OUTPUTS_DIR


INDEX_DIR = OUTPUTS_DIR / "indices"
OUTPUT_DIR = OUTPUTS_DIR / "percentile_rank_validation"
INDEX_RANGES = {
    "NDVI": (-1.0, 1.0),
    "NDRE": (-1.0, 1.0),
    "EVI2": (-2.5 / 3.4, 1.25),
}
BIN_COUNTS = (1_000, 10_000, 50_000, 100_000, 200_000)
SAMPLE_SIZE = 50_000
RANDOM_SEED = 42


def valid_mask(dataset: rasterio.io.DatasetReader, values: np.ndarray) -> np.ndarray:
    """按指数栅格的 nodata 和有限值规则筛选像元。"""
    valid = np.isfinite(values)
    if dataset.nodata is not None:
        valid &= values != dataset.nodata
    return valid


def check_common_mask(paths: dict[str, Path]) -> tuple[int, tuple[int, int]]:
    """确认三个指数使用同一网格和有效像元。"""
    datasets = {name: rasterio.open(path) for name, path in paths.items()}
    try:
        reference = datasets["NDVI"]
        count = 0
        for name, dataset in datasets.items():
            if (dataset.width, dataset.height, dataset.transform, dataset.crs) != (
                reference.width,
                reference.height,
                reference.transform,
                reference.crs,
            ):
                raise ValueError(f"{name} 栅格与 NDVI 的空间网格不一致。")

        for _, window in reference.block_windows(1):
            masks = []
            for name, dataset in datasets.items():
                values = dataset.read(1, window=window)
                masks.append(valid_mask(dataset, values))
            if any(not np.array_equal(masks[0], mask) for mask in masks[1:]):
                raise ValueError("NDVI、NDRE、EVI2 的有效像元掩膜不一致，不能按同一批像元验证。")
            count += int(masks[0].sum())
        return count, (reference.height, reference.width)
    finally:
        for dataset in datasets.values():
            dataset.close()


def histogram_rank(
    all_values: np.ndarray,
    query_values: np.ndarray,
    bins: int,
    value_range: tuple[float, float],
) -> np.ndarray:
    """用全部有效像元建直方图，估算查询像元的百分位秩。"""
    low, high = value_range
    histogram, _ = np.histogram(all_values, bins=bins, range=(low, high))
    bin_ids = np.floor((query_values - low) * (bins / (high - low))).astype(np.int64)
    bin_ids = np.clip(bin_ids, 0, bins - 1)
    cumulative = np.cumsum(histogram, dtype=np.int64)
    return (cumulative[bin_ids] - 0.5 * histogram[bin_ids]) / all_values.size


def error_metrics(estimated: np.ndarray, reference: np.ndarray) -> dict[str, float]:
    """汇总估算误差和样本秩相关。"""
    errors = estimated - reference
    absolute_errors = np.abs(errors)
    return {
        "mae": float(absolute_errors.mean()),
        "rmse": float(np.sqrt(np.mean(errors * errors))),
        "abs_error_p95": float(np.quantile(absolute_errors, 0.95)),
        "abs_error_max": float(absolute_errors.max()),
        "spearman_rho": float(spearmanr(estimated, reference).statistic),
    }


def validate_index(
    name: str,
    path: Path,
    valid_count: int,
    sample_ordinals: np.ndarray,
) -> tuple[np.ndarray, dict[int, np.ndarray], list[dict[str, float | int | str]]]:
    """用全体有效值经验秩检验一个指数。"""
    values_all = np.empty(valid_count, dtype=np.float32)
    cursor = 0
    with rasterio.open(path) as dataset:
        for _, window in dataset.block_windows(1):
            block = dataset.read(1, window=window)
            valid = valid_mask(dataset, block)
            block_values = block[valid]
            end = cursor + block_values.size
            values_all[cursor:end] = block_values
            cursor = end

    if cursor != valid_count:
        raise ValueError(f"{name} 的有效像元数在读取前后不一致。")

    sample_values = values_all[sample_ordinals].copy()
    estimates = {
        bins: histogram_rank(values_all, sample_values, bins, INDEX_RANGES[name])
        for bins in BIN_COUNTS
    }
    values_all.sort()
    left = np.searchsorted(values_all, sample_values, side="left")
    right = np.searchsorted(values_all, sample_values, side="right")
    exact_rank = (left + right) / (2.0 * valid_count)
    del left, right, values_all

    rows = []
    for bins in BIN_COUNTS:
        estimate = estimates[bins]
        metrics = error_metrics(estimate, exact_rank)
        rows.append(
            {
                "target": f"{name}_rank",
                "bin_count": bins,
                "sample_size": sample_values.size,
                "error_unit": "percentile_point",
                **{key: value * 100 if key != "spearman_rho" else value for key, value in metrics.items()},
            }
        )
    return exact_rank, estimates, rows


def main() -> None:
    """随机抽取共同有效像元，将多种箱数的直方图百分位估计与全体像元精确中秩比较并导出误差。"""
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    paths = {name: INDEX_DIR / f"winterbarley_{name.lower()}.tif" for name in INDEX_RANGES}
    missing = [str(path) for path in paths.values() if not path.is_file()]
    if missing:
        raise FileNotFoundError("找不到输入栅格：\n" + "\n".join(missing))

    valid_count, shape = check_common_mask(paths)
    if SAMPLE_SIZE > valid_count:
        raise ValueError("随机样本量不能大于有效像元总数。")
    rng = np.random.default_rng(RANDOM_SEED)
    sample_ordinals = np.sort(rng.choice(valid_count, size=SAMPLE_SIZE, replace=False))

    rank_rows = []
    exact_ranks = {}
    estimated_ranks = {}
    for name, path in paths.items():
        exact_rank, estimates, rows = validate_index(name, path, valid_count, sample_ordinals)
        exact_ranks[name] = exact_rank
        estimated_ranks[name] = estimates
        rank_rows.extend(rows)

    proxy_exact = 50.0 * (exact_ranks["EVI2"] + exact_ranks["NDRE"])
    score_rows = []
    for bins in BIN_COUNTS:
        proxy_estimated = 50.0 * (
            estimated_ranks["EVI2"][bins] + estimated_ranks["NDRE"][bins]
        )
        score_rows.append(
            {
                "target": "EVI2_NDRE_proxy_score",
                "bin_count": bins,
                "sample_size": SAMPLE_SIZE,
                "error_unit": "proxy_score_point",
                **error_metrics(proxy_estimated, proxy_exact),
            }
        )

    results = pd.DataFrame(rank_rows + score_rows)
    results.to_csv(OUTPUT_DIR / "percentile_rank_error_by_bins.csv", index=False, encoding="utf-8-sig")

    score_results = results[results["target"] == "EVI2_NDRE_proxy_score"]
    fig, axes = plt.subplots(1, 2, figsize=(10, 4.5), constrained_layout=True)
    axes[0].plot(score_results["bin_count"], score_results["mae"], marker="o", label="MAE")
    axes[0].plot(score_results["bin_count"], score_results["abs_error_p95"], marker="s", label="95th percentile")
    axes[0].set_xscale("log")
    axes[0].set_xlabel("Histogram bins (log scale)")
    axes[0].set_ylabel("Absolute proxy-score error (points)")
    axes[0].set_title("EVI2 + NDRE proxy score error")
    axes[0].grid(True, alpha=0.25)
    axes[0].legend(frameon=False)
    axes[1].plot(score_results["bin_count"], score_results["spearman_rho"], marker="o", color="#2878B5")
    axes[1].set_xscale("log")
    axes[1].set_ylim(0.99, 1.0005)
    axes[1].set_xlabel("Histogram bins (log scale)")
    axes[1].set_ylabel("Spearman rho")
    axes[1].set_title("Sample score-rank agreement")
    axes[1].grid(True, alpha=0.25)
    fig.suptitle("Sensitivity of percentile-rank approximation to bin count")
    fig.savefig(OUTPUT_DIR / "percentile_rank_bin_sensitivity.png", dpi=220)
    plt.close(fig)

    notes = (
        "Percentile-rank approximation validation\n"
        f"Input valid pixels: {valid_count:,}; raster shape: {shape[1]} x {shape[0]}\n"
        f"Random sample: {SAMPLE_SIZE:,} unique valid pixels; seed={RANDOM_SEED}\n"
        f"Histogram bin counts: {', '.join(map(str, BIN_COUNTS))}\n"
        "Reference rank: exact empirical midrank from all valid pixel values; ties receive average rank.\n"
        "Rank errors are reported in percentile points. Proxy-score errors are reported in 0-100 score points.\n"
        "This checks numerical approximation only; it does not validate biomass or yield.\n"
    )
    (OUTPUT_DIR / "README.txt").write_text(notes, encoding="utf-8")

    print(f"有效像元数：{valid_count:,}")
    print(f"随机抽样数：{SAMPLE_SIZE:,}（seed={RANDOM_SEED}）")
    print(results[results["target"].isin(["EVI2_rank", "NDRE_rank", "EVI2_NDRE_proxy_score"])].to_string(index=False))
    print(f"结果目录：{OUTPUT_DIR}")


if __name__ == "__main__":
    main()
