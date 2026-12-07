from pathlib import Path
import sys

import joblib
import numpy as np
import pandas as pd
import rasterio
from sklearn.ensemble import RandomForestRegressor
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import GroupShuffleSplit

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

try:
    from ._paths import OUTPUTS_DIR
except ImportError:
    from _paths import OUTPUTS_DIR


ORTHO_PATH = OUTPUTS_DIR / "orthomosaic" / "winterbarley_reflectance_orthomosaic_4band_repaired.tif"
TARGET_PATH = OUTPUTS_DIR / "proxy_indicator_experiment_four_way" / "proxy_evi2_ndre_50_50.tif"
OUTPUT_PATH = OUTPUTS_DIR / "proxy_model_evi2_ndre"

FEATURE_BANDS = (1, 3, 4)
ALPHA_BAND = 5
FEATURE_NAMES = ("Red", "NIR", "RedEdge")
SPATIAL_BLOCK_METERS = 20.0
MAX_SAMPLES_PER_WINDOW = 300
RANDOM_SEED = 42
NODATA_VALUE = -9999.0


def validate_inputs(ortho_path: Path, target_path: Path) -> dict:
    """检查输入文件、波段和栅格网格。"""
    for path in (ortho_path, target_path):
        if not path.is_file():
            raise FileNotFoundError(f"找不到输入文件：{path}")

    with rasterio.open(ortho_path) as src, rasterio.open(target_path) as target:
        if src.count < ALPHA_BAND:
            raise ValueError(
                f"正射影像有 {src.count} 个波段，当前设置需要至少 {ALPHA_BAND} 个波段。"
            )
        if target.count < 1:
            raise ValueError("代理分数栅格没有可读取的波段。")
        if (src.width, src.height) != (target.width, target.height):
            raise ValueError("正射影像与代理分数栅格的宽、高不一致。")
        if src.crs != target.crs:
            raise ValueError("正射影像与代理分数栅格的坐标系不一致。")
        if src.transform != target.transform:
            raise ValueError("正射影像与代理分数栅格的像元网格不一致。")

        pixel_width = abs(src.transform.a)
        pixel_height = abs(src.transform.e)
        if pixel_width == 0 or pixel_height == 0:
            raise ValueError("无法从影像变换参数读取有效像元大小。")

        print("输入影像波段数：", src.count)
        print("输入波段名称：", src.descriptions)
        print("影像尺寸：", src.width, src.height)
        print("坐标系：", src.crs)
        print("像元大小（米）：", pixel_width, pixel_height)
        print("输入与目标网格已对齐。")

        return {
            "pixel_width": pixel_width,
            "pixel_height": pixel_height,
            "width": src.width,
            "height": src.height,
        }


def sample_data(ortho_path: Path, target_path: Path) -> tuple:
    """按影像窗口抽样，构造特征、代理分数和空间区块编号。"""
    rng = np.random.default_rng(RANDOM_SEED)
    feature_samples = []
    target_samples = []
    group_samples = []
    valid_pixel_count = 0

    with rasterio.open(ortho_path) as src, rasterio.open(target_path) as target:
        block_height = max(1, round(SPATIAL_BLOCK_METERS / abs(src.transform.e)))
        block_width = max(1, round(SPATIAL_BLOCK_METERS / abs(src.transform.a)))
        blocks_per_row = (src.width + block_width - 1) // block_width

        for _, window in src.block_windows(FEATURE_BANDS[0]):
            red, nir, rededge, alpha = src.read(
                (*FEATURE_BANDS, ALPHA_BAND), window=window, out_dtype="float32"
            )
            proxy = target.read(1, window=window, out_dtype="float32")
            target_mask = target.read_masks(1, window=window) > 0

            valid = (
                (alpha > 0)
                & target_mask
                & np.isfinite(red)
                & np.isfinite(nir)
                & np.isfinite(rededge)
                & np.isfinite(proxy)
                & (red >= 0)
                & (red <= 1)
                & (nir >= 0)
                & (nir <= 1)
                & (rededge >= 0)
                & (rededge <= 1)
            )
            indices = np.flatnonzero(valid)
            valid_pixel_count += indices.size
            if indices.size == 0:
                continue

            if indices.size > MAX_SAMPLES_PER_WINDOW:
                indices = rng.choice(indices, MAX_SAMPLES_PER_WINDOW, replace=False)

            local_rows = indices // int(window.width)
            local_cols = indices % int(window.width)
            global_rows = local_rows + int(window.row_off)
            global_cols = local_cols + int(window.col_off)
            group_ids = (global_rows // block_height) * blocks_per_row + (
                global_cols // block_width
            )

            feature_samples.append(
                np.column_stack(
                    (red.flat[indices], nir.flat[indices], rededge.flat[indices])
                ).astype(np.float32, copy=False)
            )
            target_samples.append(proxy.flat[indices].astype(np.float32, copy=False))
            group_samples.append(group_ids.astype(np.int64, copy=False))

    if not feature_samples:
        raise ValueError("没有找到符合条件的有效训练像元。")

    X = np.concatenate(feature_samples, axis=0)
    y = np.concatenate(target_samples, axis=0)
    groups = np.concatenate(group_samples, axis=0)
    print("有效像元总数：", f"{valid_pixel_count:,}")
    print("抽样像元数：", f"{len(y):,}")
    print("空间区块数：", len(np.unique(groups)))
    return X, y, groups


def split_spatial_data(X: np.ndarray, y: np.ndarray, groups: np.ndarray) -> tuple:
    """按空间区块划分训练集和验证集。"""
    if np.unique(groups).size < 2:
        raise ValueError("有效空间区块少于 2 个，无法进行空间分组验证。")

    splitter = GroupShuffleSplit(n_splits=1, test_size=0.2, random_state=RANDOM_SEED)
    train_indices, test_indices = next(splitter.split(X, y, groups=groups))
    return (
        X[train_indices],
        X[test_indices],
        y[train_indices],
        y[test_indices],
    )


def train_models(X_train: np.ndarray, y_train: np.ndarray) -> dict:
    """训练线性回归基线和随机森林模型。"""
    models = {
        "linear_regression": LinearRegression(),
        "random_forest": RandomForestRegressor(
            n_estimators=200,
            min_samples_leaf=3,
            max_features=1.0,
            n_jobs=-1,
            random_state=RANDOM_SEED,
        ),
    }
    for model in models.values():
        model.fit(X_train, y_train)
    return models


def evaluate_models(models: dict, X_test: np.ndarray, y_test: np.ndarray) -> tuple:
    """计算各模型对代理分数的验证指标。"""
    rows = []
    predictions = {}
    for name, model in models.items():
        predicted = model.predict(X_test)
        predictions[name] = predicted
        rows.append(
            {
                "model": name,
                "R2_proxy_fit": r2_score(y_test, predicted),
                "RMSE_proxy_score": np.sqrt(mean_squared_error(y_test, predicted)),
                "MAE_proxy_score": mean_absolute_error(y_test, predicted),
                "validation_samples": len(y_test),
            }
        )
    return pd.DataFrame(rows), predictions


def save_results(models: dict, metrics: pd.DataFrame, output_dir: Path) -> None:
    """保存验证指标、最佳模型及预测和残差栅格。"""
    output_dir.mkdir(parents=True, exist_ok=True)
    metrics.to_csv(output_dir / "proxy_model_metrics.csv", index=False, encoding="utf-8-sig")

    best_name = str(metrics.sort_values("RMSE_proxy_score").iloc[0]["model"])
    best_model = models[best_name]
    joblib.dump(best_model, output_dir / "best_proxy_model.joblib")

    prediction_path = output_dir / "proxy_prediction.tif"
    residual_path = output_dir / "proxy_residual.tif"

    with rasterio.open(ORTHO_PATH) as src, rasterio.open(TARGET_PATH) as target:
        profile = target.profile.copy()
        profile.update(
            count=1,
            dtype="float32",
            nodata=NODATA_VALUE,
            compress="deflate",
            predictor=3,
        )

        with rasterio.open(prediction_path, "w", **profile) as pred_dst, rasterio.open(
            residual_path, "w", **profile
        ) as resid_dst:
            for _, window in src.block_windows(FEATURE_BANDS[0]):
                red, nir, rededge, alpha = src.read(
                    (*FEATURE_BANDS, ALPHA_BAND), window=window, out_dtype="float32"
                )
                proxy = target.read(1, window=window, out_dtype="float32")
                target_mask = target.read_masks(1, window=window) > 0
                valid = (
                    (alpha > 0)
                    & target_mask
                    & np.isfinite(red)
                    & np.isfinite(nir)
                    & np.isfinite(rededge)
                    & np.isfinite(proxy)
                    & (red >= 0)
                    & (red <= 1)
                    & (nir >= 0)
                    & (nir <= 1)
                    & (rededge >= 0)
                    & (rededge <= 1)
                )

                prediction = np.full(red.shape, NODATA_VALUE, dtype=np.float32)
                residual = np.full(red.shape, NODATA_VALUE, dtype=np.float32)
                if np.any(valid):
                    X_window = np.column_stack(
                        (red[valid], nir[valid], rededge[valid])
                    ).astype(np.float32, copy=False)
                    predicted_values = best_model.predict(X_window).astype(
                        np.float32, copy=False
                    )
                    prediction[valid] = predicted_values
                    residual[valid] = predicted_values - proxy[valid]

                pred_dst.write(prediction, 1, window=window)
                resid_dst.write(residual, 1, window=window)

    print("最佳模型：", best_name)
    print("结果目录：", output_dir)
    print("指标文件：", output_dir / "proxy_model_metrics.csv")
    print("代理分数预测图：", prediction_path)
    print("代理分数残差图：", residual_path)


def main() -> None:
    """执行输入检查、抽样、训练、验证和栅格输出。"""
    validate_inputs(ORTHO_PATH, TARGET_PATH)
    X, y, groups = sample_data(ORTHO_PATH, TARGET_PATH)
    X_train, X_test, y_train, y_test = split_spatial_data(X, y, groups)
    models = train_models(X_train, y_train)
    metrics, _ = evaluate_models(models, X_test, y_test)
    print(metrics.to_string(index=False))
    save_results(models, metrics, OUTPUT_PATH)


if __name__ == "__main__":
    main()
