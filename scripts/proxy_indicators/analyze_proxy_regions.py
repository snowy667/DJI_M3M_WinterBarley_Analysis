from pathlib import Path
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import rasterio
from matplotlib.ticker import MaxNLocator

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

try:
    from ._paths import OUTPUTS_DIR
except ImportError:
    from _paths import OUTPUTS_DIR


INPUT_PATH = OUTPUTS_DIR / "proxy_indicator_experiment_four_way" / "proxy_evi2_ndre_50_50.tif"
OUTPUT_DIR = OUTPUTS_DIR / "proxy_region_analysis"
REGION_SIZE_METERS = 20.0
HISTOGRAM_BINS = 1000


def percentile_from_histogram(histogram: np.ndarray, q: float) -> float:
    """用直方图箱中心估算分位数。"""
    count = int(histogram.sum())
    if count == 0:
        return float("nan")
    target = q * (count - 1)
    bin_index = int(np.searchsorted(np.cumsum(histogram), target + 1, side="left"))
    return (bin_index + 0.5) * (100.0 / HISTOGRAM_BINS)


def main() -> None:
    """读取代理指标和网格数据，计算相对区域统计并输出分区结果及其汇总图表。"""
    if not INPUT_PATH.is_file():
        raise FileNotFoundError(f"找不到代理分数栅格：{INPUT_PATH}")
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    with rasterio.open(INPUT_PATH) as src:
        pixel_width = abs(src.transform.a)
        pixel_height = abs(src.transform.e)
        if pixel_width == 0 or pixel_height == 0:
            raise ValueError("无法从栅格变换参数读取有效像元大小。")
        block_width = max(1, round(REGION_SIZE_METERS / pixel_width))
        block_height = max(1, round(REGION_SIZE_METERS / pixel_height))
        regions_per_row = (src.width + block_width - 1) // block_width
        region_count = regions_per_row * ((src.height + block_height - 1) // block_height)

        counts = np.zeros(region_count, dtype=np.int64)
        totals = np.zeros(region_count, dtype=np.float64)
        total_squares = np.zeros(region_count, dtype=np.float64)
        minimums = np.full(region_count, np.inf, dtype=np.float64)
        maximums = np.full(region_count, -np.inf, dtype=np.float64)
        histograms = np.zeros((region_count, HISTOGRAM_BINS), dtype=np.int64)

        for _, window in src.block_windows(1):
            values = src.read(1, window=window).astype(np.float64, copy=False)
            valid = (src.read_masks(1, window=window) > 0) & np.isfinite(values)
            valid &= (values >= 0) & (values <= 100)
            if not valid.any():
                continue

            local_rows, local_cols = np.nonzero(valid)
            global_rows = local_rows + int(window.row_off)
            global_cols = local_cols + int(window.col_off)
            region_ids = (global_rows // block_height) * regions_per_row + (global_cols // block_width)
            selected_values = values[valid]

            unique_ids, inverse = np.unique(region_ids, return_inverse=True)
            counts[unique_ids] += np.bincount(inverse, minlength=unique_ids.size)
            totals[unique_ids] += np.bincount(inverse, weights=selected_values, minlength=unique_ids.size)
            total_squares[unique_ids] += np.bincount(
                inverse, weights=selected_values * selected_values, minlength=unique_ids.size
            )

            for local_id, region_id in enumerate(unique_ids):
                region_values = selected_values[inverse == local_id]
                minimums[region_id] = min(minimums[region_id], float(region_values.min()))
                maximums[region_id] = max(maximums[region_id], float(region_values.max()))
                bins = np.minimum((region_values * HISTOGRAM_BINS / 100).astype(np.int64), HISTOGRAM_BINS - 1)
                histograms[region_id] += np.bincount(bins, minlength=HISTOGRAM_BINS)

        occupied = np.flatnonzero(counts)
        records = []
        grid_means = np.full((int(np.ceil(src.height / block_height)), regions_per_row), np.nan)
        for region_id in occupied:
            grid_row, grid_col = divmod(int(region_id), regions_per_row)
            row_start = grid_row * block_height
            col_start = grid_col * block_width
            row_span = min(block_height, src.height - row_start)
            col_span = min(block_width, src.width - col_start)
            center_x, center_y = src.transform * (col_start + col_span / 2, row_start + row_span / 2)
            mean = totals[region_id] / counts[region_id]
            variance = max(0.0, total_squares[region_id] / counts[region_id] - mean * mean)
            grid_means[grid_row, grid_col] = mean
            records.append(
                {
                    "region_id": int(region_id),
                    "grid_row": grid_row,
                    "grid_col": grid_col,
                    "center_easting_m": center_x,
                    "center_northing_m": center_y,
                    "valid_pixels": int(counts[region_id]),
                    "valid_area_m2": counts[region_id] * pixel_width * pixel_height,
                    "proxy_mean": mean,
                    "proxy_std_population": np.sqrt(variance),
                    "proxy_median_approx": percentile_from_histogram(histograms[region_id], 0.5),
                    "proxy_p95_approx": percentile_from_histogram(histograms[region_id], 0.95),
                    "proxy_min": minimums[region_id],
                    "proxy_max": maximums[region_id],
                }
            )

        regions = pd.DataFrame.from_records(records).sort_values("region_id")
        regions.to_csv(OUTPUT_DIR / "proxy_region_statistics.csv", index=False, encoding="utf-8-sig")

        summary = pd.DataFrame(
            [
                {"metric": "proxy_region_count", "value": len(regions)},
                {"metric": "valid_pixel_count", "value": int(counts.sum())},
                {"metric": "valid_area_m2", "value": float(counts.sum() * pixel_width * pixel_height)},
                {"metric": "region_mean_min", "value": float(regions["proxy_mean"].min())},
                {"metric": "region_mean_max", "value": float(regions["proxy_mean"].max())},
                {"metric": "region_mean_range", "value": float(regions["proxy_mean"].max() - regions["proxy_mean"].min())},
                {"metric": "region_mean_std", "value": float(regions["proxy_mean"].std(ddof=0))},
                {"metric": "region_mean_of_means", "value": float(regions["proxy_mean"].mean())},
                {"metric": "pixel_weighted_overall_mean", "value": float(totals.sum() / counts.sum())},
            ]
        )
        summary.to_csv(OUTPUT_DIR / "proxy_region_summary.csv", index=False, encoding="utf-8-sig")

        fig, ax = plt.subplots(figsize=(8, 10), constrained_layout=True)
        cmap = plt.get_cmap("viridis").copy()
        cmap.set_bad("white")
        extent = (src.bounds.left, src.bounds.right, src.bounds.bottom, src.bounds.top)
        image = ax.imshow(grid_means, cmap=cmap, vmin=0, vmax=100, extent=extent, interpolation="nearest")
        ax.set_title("EVI2 + NDRE Proxy Score by 20 m Grid Cell")
        ax.set_xlabel("Easting (m)")
        ax.set_ylabel("Northing (m)")
        ax.xaxis.set_major_locator(MaxNLocator(nbins=5))
        ax.yaxis.set_major_locator(MaxNLocator(nbins=6))
        colorbar = fig.colorbar(image, ax=ax, shrink=0.8)
        colorbar.set_label("Mean proxy score (0–100)")
        fig.savefig(OUTPUT_DIR / "proxy_region_mean_map.png", dpi=300)
        plt.close(fig)

        print(f"代理分数栅格：{INPUT_PATH}")
        print(f"区域网格：约 {block_width * pixel_width:.2f} m × {block_height * pixel_height:.2f} m")
        print(f"有效区域数：{len(regions)}")
        print(f"有效像元数：{int(counts.sum()):,}")
        print(f"区域均值范围：{regions['proxy_mean'].min():.3f}–{regions['proxy_mean'].max():.3f}")
        print(f"结果目录：{OUTPUT_DIR}")


if __name__ == "__main__":
    main()
