"""Data contracts and exports for the local prescription platform."""
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
import hashlib
import json
import zipfile

import geopandas as gpd
import numpy as np
import pandas as pd

from .prescription import PrescriptionParameters, baseline_budget, calculate_prescription, neighbor_matrix
from .platform_translate import translate,translate_data,localize_frame

ROOT = Path(__file__).resolve().parents[2]


def project_path(relative, root=ROOT):
    """将项目相对路径解析为绝对路径，并拒绝解析到项目根目录之外的路径。"""
    root = Path(root).resolve()
    path = (root / relative).resolve()
    if not path.is_relative_to(root):
        raise ValueError("数据路径必须位于项目目录内")
    return path


def load_catalog(path=None):
    """读取数据目录 JSON，并检查数据集列表非空且数据集 ID 唯一。"""
    config = json.loads(Path(path or ROOT/"data_notes/catalog.json").read_text(encoding="utf-8"))
    datasets = config["datasets"]
    if not datasets or len({x["id"] for x in datasets}) != len(datasets):
        raise ValueError("数据目录为空或存在重复数据编号")
    return datasets


def load_dataset(metadata):
    """载入田内网格、校验几何和面积，构建邻格权重，并读取情景配置与网格文件哈希。"""
    grid_path = project_path(metadata["grid_file"])
    grid = gpd.read_file(grid_path).to_crs(4326).sort_values("region_id").reset_index(drop=True)
    if grid.geometry.is_empty.any() or not grid.is_valid.all():
        raise ValueError("存在空或无效的网格几何")
    if grid.crs is None or grid.region_id.duplicated().any():
        raise ValueError("坐标系缺失或网格编号重复")
    geometric_area = grid.to_crs(metadata["analysis_crs"]).area.to_numpy()
    if not np.allclose(grid.field_area_m2, geometric_area, rtol=1e-7, atol=1e-4):
        raise ValueError("记录面积与网格田内几何面积不一致")
    prepared = neighbor_matrix(grid)
    scenario = json.loads(project_path(metadata["scenario_file"]).read_text(encoding="utf-8"))
    fingerprint = hashlib.sha256(grid_path.read_bytes()).hexdigest()
    return grid, prepared, scenario, fingerprint


@dataclass(frozen=True)
class BudgetInputs:
    crop_need: float | None
    yield_adjustment: float | None
    credited_nmin: float | None
    other_credits: float | None
    prior_n: float | None
    target_yield_t_ha: float | None = None

    def resolve(self):
        """检查氮预算必填项与目标产量，再按预算公式计算非负基准氮量；未知项不会自动按零处理。"""
        values = asdict(self)
        labels = dict(crop_need="作物氮需求", yield_adjustment="产量调整", credited_nmin="可计入供氮",
                      other_credits="其他供氮扣减", prior_n="航飞前已施氮量")
        missing = [label for key, label in labels.items() if values[key] is None]
        if missing:
            raise ValueError("请填写：" + "、".join(missing) + "。未知值不会自动作为0。")
        if self.target_yield_t_ha is not None and (not np.isfinite(self.target_yield_t_ha) or self.target_yield_t_ha <= 0):
            raise ValueError("目标产量必须为正数")
        return baseline_budget(self.crop_need, self.yield_adjustment, self.credited_nmin,
                               self.other_credits, self.prior_n)


def run_scenario(grid, prepared, metadata, parameters, *, input_mode, budget_mode,
                 budget_inputs=None, data_fingerprint=""):
    """校验输入模式和基准量，调用处方引擎计算当前方案及三种对照，随后组装来源、参数、结果和审计记录。"""
    parameters.validate()
    if input_mode not in ("demo", "custom") or budget_mode not in ("budget", "direct"):
        raise ValueError("无效的输入来源或基准量模式")
    if budget_mode == "budget":
        if budget_inputs is None:
            raise ValueError("缺少氮预算输入")
        resolved = budget_inputs.resolve()
        if abs(resolved - parameters.n0_kg_n_ha) > 1e-9:
            raise ValueError("基准量与氮预算输入不一致")
    trace = []
    computed, summary = calculate_prescription(grid, parameters, prepared, balance_trace=trace)
    comparisons = []
    for mode in ("uniform", "raw_ratio", "equal_total"):
        p = replace(parameters, response_k=0 if mode == "uniform" else parameters.response_k,
                    budget_mode="raw_ratio" if mode == "uniform" else mode)
        _, s = calculate_prescription(grid, p, prepared)
        operation = s["uniform_operation_cost_eur"] if mode == "uniform" else s["variable_operation_cost_eur"]
        comparisons.append(dict(mode=mode, total_n_kg=s["total_n_kg"], product_amount_kg=s["product_amount_kg"],
                                material_cost_eur=s["material_cost_eur"], operation_cost_eur=operation,
                                total_cost_eur=s["material_cost_eur"]+operation))
    manifest = dict(schema_version=1, created_utc=datetime.now(timezone.utc).isoformat(),
                    dataset_id=metadata["id"], observation_date=metadata["date"], season=metadata["season"],
                    crop=metadata["crop"], growth_stage=metadata["growth_stage"],
                    input_mode=input_mode, baseline_mode=budget_mode,
                    budget_inputs=asdict(budget_inputs) if budget_mode == "budget" else None,
                    input_provenance="示例假设与区域参考" if input_mode == "demo" else "用户输入，未经平台独立验证",
                    parameters=asdict(parameters), grid_sha256=data_fingerprint,
                    observed_farm_records_verified=False, scenario_only=True,
                    rate_units="kg N/ha", product_rate_units="kg product/ha", area_units="ha",
                    summary=summary, comparisons=comparisons,
                    scope="NDRE相对差异驱动的施氮情景；未进行实测氮素或施肥响应标定。",
                    device_import_status="通用GIS交换文件；未验证大疆设备导入。")
    result=dict(grid=computed, summary=summary, manifest=manifest,
                trace=pd.DataFrame(trace, columns=["iteration", "lower", "upper", "interval_width", "candidate_offset", "residual_kg_n"]),
                comparisons=pd.DataFrame(comparisons))
    if metadata.get('raster_manifest'):
        from .management import generate_management_report
        layers=json.loads(project_path(metadata['raster_manifest']).read_text(encoding='utf-8'))
        result['management']=generate_management_report(grid,metadata,layers,result)
    return result


def grouped_totals(grid):
    """按原风险等级和赋值来源分组，汇总网格数、实际面积、氮量、产品量及面积加权施氮率。"""
    result = grid.groupby(["risk_class", "assignment_method"], sort=False).agg(
        grid_count=("region_id", "size"), area_ha=("field_area_m2", lambda x:x.sum()/10000),
        total_n_kg=("amount_kg_n", "sum"), product_kg=("product_amount_kg", "sum")).reset_index()
    result["weighted_rate"] = result.total_n_kg/result.area_ha
    return result


def summarize_region(grid):
    """对所选网格按田内实际面积加权已有网格统计，并返回区域面积、网格数和覆盖合格数。"""
    if len(grid)==0:raise ValueError('查询区域为空')
    area=grid.field_area_m2.to_numpy(dtype=float)
    def mean(column):
        """忽略非有限值后，按实际田内面积计算所选网格字段的加权均值。"""
        a=grid[column].to_numpy(dtype=float);valid=np.isfinite(a)
        return float(np.average(a[valid],weights=area[valid])) if valid.any() else None
    return dict(grid_ids=grid.region_id.astype(int).tolist(),grid_count=len(grid),
                eligible_count=int(grid.eligible.sum()),area_ha=float(area.sum()/10000),
                area_weighted_ndvi_grid_median=mean('ndvi_median'),
                area_weighted_ndre_grid_median=mean('ndre_median'),
                area_weighted_evi2_grid_median=mean('evi2_median'),
                area_weighted_proxy_mean=mean('proxy_mean'),
                definition='按实际田内面积加权的已有网格统计汇总，不是查询区原分辨率像元的重新统计。')


def export_files(result, prepared, language='zh'):
    # Keep machine-readable field names stable across export languages.
    """把结果整理为 CSV、WGS84 GeoJSON、情景清单和求解审计文件，再打包为 ZIP；机器字段名保持稳定。"""
    grid = localize_frame(result["grid"],language,columns=False)
    csv = grid.drop(columns="geometry").to_csv(index=False).encode("utf-8-sig")
    geojson = grid.to_crs(4326).to_json(drop_id=True, na="null").encode("utf-8")
    manifest = json.dumps(translate_data(result["manifest"],language), ensure_ascii=False, indent=2, allow_nan=False).encode("utf-8")
    audit = prepared[2].copy()
    if not audit.empty:
        audit = audit.merge(grid[["region_id", "rate_kg_n_ha"]].rename(columns={"region_id":"source_id", "rate_kg_n_ha":"source_rate_kg_n_ha"}), on="source_id", validate="many_to_one")
        audit["weighted_rate_contribution"] = audit.weight*audit.source_rate_kg_n_ha
    files = {"prescription.csv":csv, "prescription.geojson":geojson, "scenario.json":manifest,
             "balance_trace.csv":result["trace"].to_csv(index=False).encode("utf-8-sig"),
             "neighbor_weights.csv":audit.to_csv(index=False).encode("utf-8-sig"),
             "README.txt":("处方按原田界内的实际面积计算。GeoJSON为WGS84。\n"
                            "rate_kg_n_ha为纯氮率；product_rate_kg_ha为肥料产品率；不能混用。\n"
                            "amount_kg_n与product_amount_kg分别为格内纯氮量和产品量。\n"
                            "详情与输入来源见scenario.json。本包为情景输出，设备导入未验证。\n").encode("utf-8")}
    if language=='en':
        files['README.txt']=("Quantities use the actual area inside the original field boundary. GeoJSON uses WGS84.\n"
                             "rate_kg_n_ha is elemental-N rate; product_rate_kg_ha is fertilizer-product rate.\n"
                             "amount_kg_n and product_amount_kg are their respective in-grid quantities.\n"
                             "Inputs and provenance are in scenario.json. This is a scenario output; equipment import is unverified.\n").encode('utf-8')
    if 'management' in result:
        from .management import management_markdown,management_table
        report=translate_data(result['management'],language)
        files['management_advice.json']=json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False).encode('utf-8')
        files['management_advice.csv']=localize_frame(management_table(report),language).to_csv(index=False).encode('utf-8-sig')
        files['management_advice.md']=translate(management_markdown(report),language).encode('utf-8')
    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():archive.writestr(name, content)
    files["prescription_bundle.zip"] = buffer.getvalue()
    return files
