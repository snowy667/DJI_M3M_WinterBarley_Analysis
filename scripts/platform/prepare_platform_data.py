"""Export the compact grid needed by the local prescription platform."""
from pathlib import Path
import json
import hashlib
import geopandas as gpd
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]


def main():
    """把研究成果整理为平台可读取的网格属性、来源清单和情景配置，并写入部署目录。"""
    base = ROOT / "outputs/risk_zoning"
    csv_path = base / "tables/risk_grid_statistics.csv"
    geo_path = base / "vectors/risk_zones_20m.geojson"
    geometry = gpd.read_file(geo_path).to_crs(32633)[["region_id", "geometry"]]
    grid = geometry.merge(pd.read_csv(csv_path), on="region_id", validate="one_to_one")
    grid = grid.sort_values("region_id").reset_index(drop=True)
    grid["field_area_m2"] = grid.area
    growth_path=ROOT/"outputs/proxy_region_analysis/proxy_region_statistics.csv"
    growth=pd.read_csv(growth_path)[["region_id","proxy_mean","proxy_median_approx","proxy_std_population"]]
    grid=grid.merge(growth,on="region_id",validate="one_to_one")
    review_path=ROOT/"outputs/risk_zoning/tables/priority_review.csv"
    evidence=["edge5_percentile","edge5_retained_fraction","mask_base_percentile","mask_min_percentile",
              "mask_max_percentile","mask_tail_retained_settings","mask_settings"]
    grid=grid.merge(pd.read_csv(review_path)[["region_id"]+evidence],on="region_id",how="left",validate="one_to_one")
    columns = ["region_id", "grid_row", "grid_col", "eligible", "valid_area_m2",
               "field_area_m2", "ndvi_median", "ndre_median", "evi2_median", "coverage_fraction",
               "ndre_percentile_rank", "risk_code", "risk_class", "review_note",
               "is_relative_high_reference", "proxy_mean", "proxy_median_approx", "proxy_std_population", "geometry"]+evidence
    target = ROOT / "app/data/winter_barley_20240405_ec30.geojson"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(grid[columns].to_crs(4326).to_json(drop_id=True, na="null"), encoding="utf-8")
    audit = dict(rows=len(grid), sources=int(grid.eligible.sum()),
                 physical_field_area_ha=float(grid.field_area_m2.sum()/10000),
                 inputs={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest()
                         for p in [csv_path, geo_path, growth_path, review_path]},
                 output_sha256=hashlib.sha256(target.read_bytes()).hexdigest())
    target.with_suffix(".audit.json").write_text(json.dumps(audit, indent=2), encoding="utf-8")
    print(target)


if __name__ == "__main__":
    main()
