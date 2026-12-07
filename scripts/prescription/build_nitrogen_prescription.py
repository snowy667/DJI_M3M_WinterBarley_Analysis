"""Parameterized nitrogen allocation scenarios and GIS exports.

Run with the project Python. The reusable engine is src/m3m/prescription.py.
"""
from pathlib import Path
import argparse
from dataclasses import replace
import hashlib
import json
import platform
import sys
import zipfile
import xml.etree.ElementTree as ET
import numpy as np
import pandas as pd
import geopandas as gpd
import rasterio
from rasterio.transform import Affine
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import Normalize, TwoSlopeNorm
from matplotlib.cm import ScalarMappable
from matplotlib.patches import Patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from m3m.prescription import PrescriptionParameters, baseline_budget, neighbor_matrix, calculate_prescription


def write_json(path, obj):
    """以 UTF-8 写入可复核的 JSON 参数、汇总或审计结果。"""
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")


def load_grid():
    """载入处方源网格并检查必需字段、几何坐标系和网格编号。"""
    base = ROOT / "outputs/risk_zoning"
    f = pd.read_csv(base / "tables/risk_grid_statistics.csv")
    g = gpd.read_file(base / "vectors/risk_zones_20m.geojson").to_crs(32633)
    g = g[["region_id", "geometry"]].merge(f, on="region_id", validate="one_to_one")
    g = g.sort_values("region_id").reset_index(drop=True)
    g["field_area_m2"] = g.area
    g["field_area_ha"] = g.field_area_m2 / 10000
    if g.geometry.is_empty.any() or (~g.is_valid).any():
        raise ValueError("Invalid clipped grid polygons")
    b = json.loads((ROOT / "outputs/nitrogen_risk/analysis_summary.json").read_text(encoding="utf-8"))["grid"]
    g["full_grid_area_m2"] = abs(b["grid_transform"][0]*b["grid_transform"][4])
    g["field_fraction_of_full_grid"] = g.field_area_m2 / g.full_grid_area_m2
    g["coverage_vs_field_fraction_difference"] = g.coverage_fraction-g.field_fraction_of_full_grid
    return g, b


def map_format(ax, field):
    """为输出地图准备统一坐标、图层属性和绘图格式。"""
    field.boundary.plot(ax=ax, color="#555555", linewidth=.7)
    ax.set_aspect("equal")
    ax.ticklabel_format(useOffset=False, style="plain")
    ax.tick_params(labelsize=8, axis="x", labelrotation=30)
    ax.set_xlabel("东坐标 / m", fontsize=9)
    ax.set_ylabel("北坐标 / m", fontsize=9)


def figures(g, audit, coef, budgets, costs, out, default):
    """绘制逐格处方率与来源图，并生成处方分布和汇总图件。"""
    plt.rcParams.update({"font.sans-serif": ["Microsoft YaHei"], "axes.unicode_minus": False})
    field = gpd.GeoDataFrame(geometry=[g.geometry.union_all()], crs=g.crs)
    interp = g[~g.eligible]
    norm = Normalize(default.n0_kg_n_ha*(1-default.maximum_adjustment),
                     default.n0_kg_n_ha*(1+default.maximum_adjustment))
    fig, axs = plt.subplots(1, 3, figsize=(12, 8.7), constrained_layout=True)
    g.plot(ax=axs[0], column="rate_kg_n_ha", cmap="RdYlBu_r", norm=norm, edgecolor="white", linewidth=.2)
    interp.boundary.plot(ax=axs[0], color="#6f6f6f", linewidth=.35)
    cb = fig.colorbar(ScalarMappable(norm=norm, cmap="RdYlBu_r"), ax=axs[0], shrink=.6, pad=.02)
    cb.set_label("kg N/ha")
    axs[0].set_title("逐格施氮率")
    g.plot(ax=axs[1], color=np.where(g.eligible,"#cbe3d6","#e9b779"), edgecolor="white", linewidth=.25)
    g[g.search_radius_cells == 2].boundary.plot(ax=axs[1], color="#6b2d87", linewidth=1.6)
    axs[1].legend(handles=[Patch(facecolor="#cbe3d6",label="NDRE 计算 243格"),
        Patch(facecolor="#e9b779",label="邻格插值 88格"),Patch(facecolor="none",edgecolor="#6b2d87",label="扩展至第2圈 1格")],
        loc="lower left", fontsize=8, frameon=False)
    axs[1].set_title("施氮率来源")
    dnorm=TwoSlopeNorm(vmin=-default.maximum_adjustment,vcenter=0,vmax=default.maximum_adjustment)
    g.plot(ax=axs[2], column="adjustment_delta", cmap="RdBu_r", norm=dnorm, edgecolor="white", linewidth=.2)
    cb=fig.colorbar(ScalarMappable(norm=dnorm,cmap="RdBu_r"), ax=axs[2], shrink=.6,pad=.02)
    cb.set_label("相对基准调整率 Δ")
    axs[2].set_title("全田总量平衡后的调整率")
    for ax in axs: map_format(ax,field)
    fig.suptitle(f"2024年4月5日冬大麦春季处方计算   N0={default.n0_kg_n_ha:g} kg N/ha",fontsize=15)
    fig.savefig(out/"figures/prescription_overview.png",dpi=200)
    plt.close(fig)
    merged=audit.merge(g[["region_id","risk_code"]].rename(columns={"region_id":"source_id"}),on="source_id")
    choices=[]
    for rid,sub in merged.groupby("target_id"):
        if 3 in set(sub.risk_code): choices.append(int(rid))
    choices=choices[:2]
    for rid,sub in merged.groupby("target_id"):
        if {1,2}.issubset(set(sub.risk_code)) and rid not in choices:
            choices.append(int(rid)); break
    choices.extend(g.loc[g.search_radius_cells==2,"region_id"].astype(int).tolist())
    choices=list(dict.fromkeys(choices))[:4]
    ex=[]
    fig,axs=plt.subplots(2,2,figsize=(10.5,8.5),constrained_layout=True)
    colors={0:"#d5d5d5",1:"#cbe3d6",2:"#f5c46d",3:"#c84343"}
    for ax,rid in zip(axs.ravel(),choices):
        target=g[g.region_id==rid].iloc[0]
        take=g[(abs(g.grid_row-target.grid_row)<=2)&(abs(g.grid_col-target.grid_col)<=2)]
        take.plot(ax=ax,color=take.risk_code.map(colors),edgecolor="white",linewidth=.8)
        g[g.region_id==rid].boundary.plot(ax=ax,color="#174c83",linewidth=2)
        sub=audit[audit.target_id==rid]
        for r in take[take.region_id.isin(sub.source_id)].itertuples():
            pos=r.geometry.representative_point()
            ax.text(pos.x,pos.y,f"{r.region_id}\n{r.rate_kg_n_ha:.1f}",ha="center",va="center",fontsize=7)
        pos=target.geometry.representative_point()
        ax.annotate(f"{rid}\n{target.rate_kg_n_ha:.1f}",xy=(pos.x,pos.y),xytext=(15,15),textcoords="offset points",
                    fontsize=8,color="#174c83",arrowprops=dict(arrowstyle="-",color="#174c83"))
        ax.set_title(f"灰格 {rid} → {target.rate_kg_n_ha:.2f} kg N/ha  第{target.search_radius_cells}圈")
        ax.set_aspect("equal");ax.set_axis_off()
        ex.append(dict(region_id=rid,rate_kg_n_ha=float(target.rate_kg_n_ha),radius=int(target.search_radius_cells),
                       source_ids=target.source_neighbor_ids,weights=target.source_neighbor_weights))
    fig.suptitle("灰格邻域插值示例   格内标注为 编号及 kg N/ha   蓝框为目标灰格",fontsize=13)
    fig.savefig(out/"figures/neighbor_interpolation_examples.png",dpi=210);plt.close(fig)
    pd.DataFrame(ex).to_csv(out/"tables/interpolation_examples.csv",index=False,encoding="utf-8-sig")
    fig,axs=plt.subplots(1,2,figsize=(10.5,4.6),constrained_layout=True)
    main=coef[coef.budget_mode=="equal_total"]
    for cap,color in ((.1,"#2b6ca3"),(.2,"#c47728")):
        sub=main[np.isclose(main.maximum_adjustment,cap)]
        axs[0].plot(sub.response_k,sub.minimum_rate,"o--",color=color,label=f"上限±{cap:.0%} 最小")
        axs[0].plot(sub.response_k,sub.maximum_rate,"s-",color=color,label=f"上限±{cap:.0%} 最大")
        raw=coef[(coef.budget_mode=="raw_ratio")&np.isclose(coef.maximum_adjustment,cap)]
        axs[1].plot(raw.response_k,raw.n_difference_kg/raw.uniform_n_kg*100,"o-",color=color,label=f"直接比例 上限±{cap:.0%}")
    axs[0].set_ylabel("全田施氮率范围 / kg N/ha");axs[0].set_title("调整强度与施氮率范围")
    axs[1].axhline(0,color="#444444",linestyle="--",label="总量平衡模式")
    axs[1].set_ylabel("相对均匀施肥的总氮量变化 / %");axs[1].set_title("直接比例与总量平衡对照")
    for ax in axs: ax.set_xlabel("NDRE 转换系数 k");ax.legend(fontsize=8);ax.grid(alpha=.2)
    fig.savefig(out/"figures/parameter_sensitivity.png",dpi=220);plt.close(fig)
    fig,axs=plt.subplots(1,2,figsize=(10.5,4.8),constrained_layout=True)
    for credit,color in ((0,"#2b6ca3"),(20,"#c47728")):
        sub=budgets[budgets.other_credits_kg_n_ha==credit]
        axs[0].plot(sub.assumed_prior_n,sub.n0_kg_n_ha,"o-",label=f"其他供氮扣减 {credit:g} kg N/ha",color=color)
    axs[0].set_xlabel("已施氮量输入 / kg N/ha");axs[0].set_ylabel("剩余基准量 N0 / kg N/ha")
    axs[0].set_title("基准量对管理输入的响应");axs[0].legend(fontsize=8);axs[0].grid(alpha=.2)
    axs[0].set_xticks([0,20,40,60,80])
    base=costs[np.isclose(costs.product_price_eur_kg,default.product_price_eur_kg)]
    names=["均匀施肥","直接NDRE比例","总量平衡"]
    mat=base.material_cost_eur.to_numpy();ops=base.operation_cost_eur.to_numpy()
    axs[1].bar(names,mat,label="肥料材料成本",color="#8db6cc")
    axs[1].bar(names,ops,bottom=mat,label="作业成本",color="#e9b779")
    for i,val in enumerate(mat+ops):axs[1].text(i,val+8,f"{val:.1f}",ha="center",fontsize=9)
    axs[1].set_ylim(0,(mat+ops).max()*1.14);axs[1].set_ylabel("全田成本 / EUR")
    axs[1].set_title("固定价格及作业费条件下的成本");axs[1].legend(fontsize=8)
    fig.savefig(out/"figures/budget_and_cost_sensitivity.png",dpi=220);plt.close(fig)


def export_geo(g, info, out):
    """导出处方空间结果为常用 GIS 格式，并保留纯氮率、产品率和来源字段。"""
    safe=g.copy()
    safe.to_file(out/"vectors/prescription_20m.gpkg",layer="prescription",driver="GPKG")
    safe.to_crs(4326).to_file(out/"vectors/prescription_20m.geojson",driver="GeoJSON")
    shape=safe[["region_id","rate_kg_n_ha","product_rate_kg_ha","field_area_ha","assignment_method","search_radius_cells","geometry"]].copy()
    shape.columns=["grid_id","N_kg_ha","rate","area_ha","fill","radius","geometry"]
    folder=out/"vectors/shapefile_wgs84";folder.mkdir(exist_ok=True)
    shape.to_crs(4326).to_file(folder/"prescription.shp",encoding="UTF-8")
    with zipfile.ZipFile(out/"vectors/prescription_shapefile_wgs84.zip","w",zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(folder.glob("prescription.*")):archive.write(path,path.name)
    for column,filename in [("rate_kg_n_ha","nitrogen_rate_20m.tif"),("product_rate_kg_ha","product_rate_20m.tif"),("search_radius_cells","interpolation_radius_20m.tif")]:
        arr=np.full((info["grid_rows"],info["grid_cols"]),-9999,dtype="float32")
        arr[g.grid_row.astype(int),g.grid_col.astype(int)]=g[column].to_numpy(dtype="float32")
        with rasterio.open(out/"rasters"/filename,"w",driver="GTiff",height=arr.shape[0],width=arr.shape[1],count=1,
                           dtype="float32",crs=info["crs"],transform=Affine(*info["grid_transform"]),nodata=-9999,compress="deflate") as dst:
            dst.write(arr,1);dst.update_tags(scenario_only="true",quantity=column,edge_cells="values apply only within the original field polygon")


def main():
    """读取情景参数和源网格，调用处方引擎求解，再写出逐格结果、审计表、空间文件和报告图件。"""
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario",type=Path,default=ROOT/"data_notes/scenario.json")
    parser.add_argument("--output",type=Path,default=ROOT/"outputs/prescription")
    parser.add_argument("--n0",type=float);parser.add_argument("--k",type=float)
    parser.add_argument("--max-adjustment",type=float);parser.add_argument("--budget-mode",choices=["equal_total","raw_ratio"])
    parser.add_argument("--product-n-fraction",type=float);parser.add_argument("--product-price",type=float)
    args=parser.parse_args()
    cfg=json.loads(args.scenario.read_text(encoding="utf-8"))
    values=cfg["default_parameters"].copy()
    overrides={"n0_kg_n_ha":args.n0,"response_k":args.k,"maximum_adjustment":args.max_adjustment,
               "budget_mode":args.budget_mode,"product_n_fraction":args.product_n_fraction,"product_price_eur_kg":args.product_price}
    values.update({k:v for k,v in overrides.items() if v is not None})
    default=PrescriptionParameters(**values);default.validate()
    out=args.output
    for name in ("tables","vectors","rasters","figures"): (out/name).mkdir(parents=True,exist_ok=True)
    g,info=load_grid();prepared=neighbor_matrix(g);src,W,audit=prepared
    balance_trace=[]
    computed,summary=calculate_prescription(g,default,prepared,balance_trace=balance_trace)
    b=cfg["scenario_budget"]
    derived=baseline_budget(b["crop_need_kg_n_ha"],b["yield_adjustment_kg_n_ha"],b["credited_regional_nmin_kg_n_ha"],
                            b["other_credits_kg_n_ha"],b["assumed_already_applied_n_kg_n_ha"])
    cfg["resolved_parameters"]=values;cfg["n0_override_used"]=args.n0 is not None;cfg["reference_budget_n0"]=derived
    tables=out/"tables"
    pd.DataFrame(balance_trace,columns=["iteration","lower","upper","interval_width","candidate_offset","residual_kg_n"]).to_csv(
        tables/"balance_solver_trace.csv",index=False,encoding="utf-8-sig")
    computed.drop(columns="geometry").to_csv(tables/"prescription_grid_details.csv",index=False,encoding="utf-8-sig")
    user_columns={"region_id":"网格编号","ndre_median":"NDRE中位数","risk_class":"原风险等级",
        "assignment_method":"赋值方式","field_area_m2":"田内面积_m2","rate_kg_n_ha":"施氮率_kgN每ha",
        "amount_kg_n":"纯氮量_kgN","product_rate_kg_ha":"肥料产品率_kg每ha","product_amount_kg":"肥料产品量_kg",
        "material_cost_eur":"材料费_EUR","source_neighbor_ids":"插值源编号","source_neighbor_weights":"插值源权重",
        "search_radius_cells":"搜索圈数","review_note":"核查备注"}
    readable=computed[list(user_columns)].rename(columns=user_columns).copy()
    readable["赋值方式"]=readable["赋值方式"].replace({"ndre_scenario":"NDRE计算","neighbor_interpolation":"邻格插值"})
    readable.to_csv(tables/"施氮量明细.csv",index=False,encoding="utf-8-sig")
    audit=audit.merge(computed[["region_id","risk_class","rate_kg_n_ha"]].rename(columns={"region_id":"source_id","rate_kg_n_ha":"source_rate_kg_n_ha"}),on="source_id")
    audit["weighted_rate_contribution"]=audit.weight*audit.source_rate_kg_n_ha
    audit.to_csv(tables/"neighbor_interpolation_weights.csv",index=False,encoding="utf-8-sig")
    group=computed.groupby(["risk_code","risk_class","assignment_method"],sort=True).agg(grid_count=("region_id","size"),
        field_area_ha=("field_area_ha","sum"),mean_rate_kg_n_ha=("rate_kg_n_ha","mean"),
        total_n_kg=("amount_kg_n","sum"),product_kg=("product_amount_kg","sum"),material_eur=("material_cost_eur","sum")).reset_index()
    group["area_weighted_rate_kg_n_ha"]=group.total_n_kg/group.field_area_ha
    group.to_csv(tables/"risk_and_interpolation_totals.csv",index=False,encoding="utf-8-sig")
    records=[]
    for k in cfg["sensitivity"]["response_k"]:
        for cap in cfg["sensitivity"]["maximum_adjustment"]:
            for mode in ("raw_ratio","equal_total"):
                _,s=calculate_prescription(g,replace(default,response_k=k,maximum_adjustment=cap,budget_mode=mode),prepared)
                records.append(s)
    coef=pd.DataFrame(records);coef.to_csv(tables/"coefficient_sensitivity.csv",index=False,encoding="utf-8-sig")
    solver_columns=["response_k","maximum_adjustment","balance_tolerance_kg_n","balance_max_iterations",
        "balance_initial_lower","balance_initial_upper","balance_initial_lower_residual_kg_n",
        "balance_initial_upper_residual_kg_n","balance_iterations","balancing_offset",
        "balance_final_lower","balance_final_upper","balance_final_interval_width",
        "balance_solver_residual_kg_n","n_difference_kg","balance_converged","balance_status"]
    coef.loc[coef.budget_mode=="equal_total",solver_columns].to_csv(
        tables/"balance_solver_diagnostics.csv",index=False,encoding="utf-8-sig")
    records=[]
    for prior in cfg["sensitivity"]["already_applied_n_kg_n_ha"]:
        for credit in cfg["sensitivity"]["other_credits_kg_n_ha"]:
            n0=baseline_budget(b["crop_need_kg_n_ha"],b["yield_adjustment_kg_n_ha"],b["credited_regional_nmin_kg_n_ha"],credit,prior)
            _,s=calculate_prescription(g,replace(default,n0_kg_n_ha=n0),prepared)
            s.update(assumed_prior_n=prior,other_credits_kg_n_ha=credit);records.append(s)
    budgets=pd.DataFrame(records);budgets.to_csv(tables/"baseline_budget_sensitivity.csv",index=False,encoding="utf-8-sig")
    records=[]
    for price in cfg["sensitivity"]["product_price_eur_kg"]:
        for mode in ("uniform","raw_ratio","equal_total"):
            p=replace(default,product_price_eur_kg=price,response_k=0 if mode=="uniform" else default.response_k,
                      budget_mode="raw_ratio" if mode=="uniform" else mode)
            _,s=calculate_prescription(g,p,prepared)
            op=s["uniform_operation_cost_eur"] if mode=="uniform" else s["variable_operation_cost_eur"]
            records.append(dict(mode=mode,product_price_eur_kg=price,total_n_kg=s["total_n_kg"],product_kg=s["product_amount_kg"],
                material_cost_eur=s["material_cost_eur"],operation_cost_eur=op,total_cost_eur=s["material_cost_eur"]+op))
    costs=pd.DataFrame(records);costs.to_csv(tables/"cost_scenarios.csv",index=False,encoding="utf-8-sig")
    export_geo(computed,info,out)
    figures(computed,audit,coef,budgets,costs,out,default)
    checks={"rows":len(g),"eligible":int(g.eligible.sum()),"interpolated":int((~g.eligible).sum()),
        "interpolation_radius_counts":{str(int(k)):int(v) for k,v in computed.loc[~g.eligible,"search_radius_cells"].value_counts().items()},
        "all_neighbor_weights_sum_one":bool(np.allclose(audit.groupby("target_id").weight.sum(),1,atol=1e-12)),
        "all_matrix_rows_sum_one":bool(np.allclose(W.sum(axis=1),1,atol=1e-12)),
        "all_rates_inside_cap":bool((abs(computed.adjustment_delta)<=default.maximum_adjustment+1e-12).all()),
        "all_88_use_original_sources":bool(audit.source_id.isin(g.loc[g.eligible,"region_id"]).all()),
        "polygon_partition_error_m2":float(abs(g.field_area_m2.sum()-g.geometry.union_all().area)),
        "raster_pixel_vs_polygon_area_difference_m2":float(g.valid_area_m2.sum()-g.field_area_m2.sum()),
        "equal_total_n_error_kg":float(summary["n_difference_kg"]) if default.budget_mode=="equal_total" else None,
        "balance_converged":summary["balance_converged"]}
    if not all(checks[k] for k in ("all_neighbor_weights_sum_one","all_matrix_rows_sum_one","all_rates_inside_cap","all_88_use_original_sources")):
        raise AssertionError(checks)
    if default.budget_mode=="equal_total" and abs(summary["n_difference_kg"])>default.balance_tolerance_kg_n+1e-12:
        raise AssertionError("Equal-total N constraint failed")
    for file in ("nitrogen_rate_20m.tif","product_rate_20m.tif"):
        with rasterio.open(out/"rasters"/file) as ds:
            band=ds.read(1);col="rate_kg_n_ha" if file.startswith("nitrogen") else "product_rate_kg_ha"
            if not np.allclose(band[g.grid_row,g.grid_col],computed[col],rtol=1e-6):raise AssertionError("Raster mismatch")
    summary["checks"]=checks
    summary["review_grid_records"]=computed.loc[computed.region_id.isin([176,212,241,171,174,194,195]),
        ["region_id","risk_class","rate_kg_n_ha","adjustment_delta","review_note"]].to_dict("records")
    summary["class_totals"]=group.to_dict("records")
    summary["software_versions"]={"python":platform.python_version(),"numpy":np.__version__,"pandas":pd.__version__,
                                  "geopandas":gpd.__version__,"rasterio":rasterio.__version__,"matplotlib":matplotlib.__version__}
    summary["source_sha256"]={str(p.relative_to(ROOT) if p.is_relative_to(ROOT) else p):hashlib.sha256(p.read_bytes()).hexdigest() for p in
        [ROOT/"outputs/risk_zoning/tables/risk_grid_statistics.csv",ROOT/"outputs/risk_zoning/vectors/risk_zones_20m.geojson",args.scenario,
         Path(__file__),ROOT/"src/m3m/prescription.py"]}
    write_json(out/"prescription_summary.json",summary);write_json(out/"scenario_resolved.json",cfg)
    write_json(out/"validation_checks.json",checks)
    write_json(out/"platform_dataset_manifest.json",dict(dataset_id=cfg["dataset_id"],date=cfg["observation_date"],crop=cfg["crop"],
        growth_stage=cfg["growth_stage"],season=cfg["season"],scenario_only=True,geojson="vectors/prescription_20m.geojson",
        grid_table="tables/prescription_grid_details.csv",parameters="scenario_resolved.json",summary="prescription_summary.json",
        engine="m3m.prescription.calculate_prescription",rate_units="kg N/ha",product_rate_units="kg product/ha",
        unavailable_seasons=["winter","summer","autumn"],dji_import_status="generic GIS interchange; no app/controller import validation"))
    (out/"README.md").write_text(f'''# 成果入口

先看项目 outputs/reports 目录中的空间稳定性补充版实验报告，相关声明见引言和结论。

常用文件只需先看三个：

1. figures/prescription_overview.png：处方图、来源和调整率。
2. tables/施氮量明细.csv：中文列名的331格面积、率、总量、邻格来源及核查备注。
3. tables/neighbor_interpolation_weights.csv：需要复算灰格时查看逐源权重。

默认N0={default.n0_kg_n_ha:g} kg N/ha，k={default.response_k:g}，上限±{default.maximum_adjustment:.0%}，模式{default.budget_mode}。
田内面积{summary['field_area_ha']:.4f} ha，总氮量{summary['total_n_kg']:.2f} kg N；逐格率{summary['minimum_rate']:.2f}—{summary['maximum_rate']:.2f} kg N/ha。
243格直接计算，88格邻格插值（87格第1圈，931号第2圈）。所有插值均使用原合格格，权重以源有效覆盖面积归一化。

默认N0=70来自180−50−0−60；已施氮60和其他扣减0是演示输入。土壤、前茬和区域参考有来源，未知的实际管理记录仍保留null。产品含氮46%、价格与作业费也在scenario_resolved.json逐项记录。

GIS数据在vectors和rasters；统计和敏感性在tables。Shapefile中rate为产品kg/ha，N_kg_ha为纯氮kg N/ha；设备导入尚未验证。栅格边格值仅作用于田界内部分。

复现与参数修改见项目data_notes/prescription.md，平台入口见platform_dataset_manifest.json。

平衡求解：预算残差绝对容差{default.balance_tolerance_kg_n:g} kg N，最多{default.balance_max_iterations}次。
主设置实际迭代{summary['balance_iterations']}次；终止原因{summary['balance_status']}，预算差{summary['n_difference_kg']:.6e} kg N。
完整12组k/d结果见tables/coefficient_sensitivity.csv；6组求解记录见tables/balance_solver_diagnostics.csv；主设置逐步记录见tables/balance_solver_trace.csv。
空间稳定性由scripts/prescription/analyze_prescription_stability.py另行生成，结果在spatial_stability目录；覆盖6组总量平衡情景、面积加权高施氮区重合、率差及限幅情况。
''',encoding="utf-8")
    print(json.dumps({"output":str(out),"summary":summary},ensure_ascii=True,indent=2))


if __name__=="__main__":main()
