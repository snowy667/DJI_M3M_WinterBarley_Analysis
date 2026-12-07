"""Flight-path (flight-line) confirmation for the M3M winter-barley mission.

Everything is derived from the captures' own DJI XMP: RTK position, altitude,
gimbal/flight attitude, velocities, RTK quality and calibrated focal length.
The only external inputs are the image dimensions and the field boundary.

Prints a report and writes a figure.
"""

from __future__ import annotations

import collections
import csv
import math
import re
from datetime import datetime
from pathlib import Path
import sys
from xml.etree import ElementTree

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import rasterio  # noqa: E402
from pyproj import Transformer  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

try:
    from ._paths import DATASET_DIR, OUTPUTS_DIR
except ImportError:
    from _paths import DATASET_DIR, OUTPUTS_DIR

DATASET = DATASET_DIR / "90m_RGBMSP_RTK_Overlap7080" / "Dataset"
BOUNDARY = DATASET_DIR / "boundary.gpkg"
OUT_FIG = OUTPUTS_DIR / "reports" / "flight_path.png"
OUT_CSV = OUTPUTS_DIR / "reports" / "flight_path_metadata.csv"

IMAGE_W, IMAGE_H = 2592, 1944
DJI_NS = "http://www.dji.com/drone-dji/1.0/"
NUM_FIELDS = (
    "RelativeAltitude", "AbsoluteAltitude",
    "GimbalPitchDegree", "GimbalRollDegree", "GimbalYawDegree",
    "FlightXSpeed", "FlightYSpeed",
    "RtkStdLon", "RtkStdLat", "RtkStdHgt", "CalibratedFocalLength",
)
MIN_LINE_PHOTOS = 5
AXIS_TOLERANCE_DEG = 10.0


def read_xmp(path: Path) -> dict[str, str]:
    """从影像XMP中提取无人机位置、姿态和拍摄时间等元数据供航迹分析。"""
    with rasterio.open(path) as src:
        raw = src.tags(ns="xml:XMP").get("xml:XMP")
    if not raw:
        return {}
    packet = raw[raw.find("<?"):] if "<?" in raw else raw
    root = ElementTree.fromstring(packet)
    out: dict[str, str] = {}
    for desc in root.iter():
        for key, value in desc.attrib.items():
            if key.startswith("{" + DJI_NS + "}"):
                out[key.rsplit("}", 1)[-1]] = value
    return out


def as_float(meta: dict[str, str], key: str) -> float:
    """把可选元数据安全转换为浮点数；缺失或格式错误时返回空值。"""
    try:
        return float(meta[key])
    except (KeyError, ValueError):
        return float("nan")


def circular_mean_deg(values: np.ndarray) -> tuple[float, float]:
    """用单位圆向量平均角度，避免跨越0/360度时普通算术平均失真。"""
    comp = np.mean(np.exp(1j * np.radians(values)))
    mean = float(np.degrees(np.angle(comp)))
    spread = float(np.degrees(np.sqrt(-2.0 * np.log(max(1e-12, abs(comp))))))
    return mean, spread


def load_field_vertices() -> tuple[np.ndarray, np.ndarray] | None:
    """Return the field boundary vertices in EPSG:32633."""
    if not BOUNDARY.is_file():
        return None
    try:
        import geopandas as gpd
    except ImportError:
        return None
    frame = gpd.read_file(BOUNDARY).to_crs("EPSG:32633")
    xs: list[float] = []
    ys: list[float] = []
    for geom in frame.geometry:
        if geom is None or geom.is_empty:
            continue
        parts = [geom] if geom.geom_type == "Polygon" else list(getattr(geom, "geoms", []))
        for polygon in parts:
            coords = np.asarray(polygon.exterior.coords)
            xs.extend(coords[:, 0].tolist())
            ys.extend(coords[:, 1].tolist())
    if not xs:
        return None
    area = float(frame.geometry.area.sum())
    print(f"  field boundary: {len(xs)} vertices, area {area:.0f} m2 = {area / 10000:.3f} ha")
    return np.asarray(xs), np.asarray(ys)


def main() -> int:
    """汇总照片XMP位置和姿态，构建航带轨迹并与田界及指数图层叠加检查。"""
    files = sorted(DATASET.glob("*_MS_NIR.TIF"))
    print(f"NIR captures: {len(files)}")

    rows: list[dict] = []
    for path in files:
        meta = read_xmp(path)
        match = re.search(r"_(\d{8})(\d{6})_(\d{4})_", path.stem)
        if not match or not meta:
            continue
        rows.append(
            {
                "gid": match.group(3),
                "time": datetime.strptime(match.group(1) + match.group(2), "%Y%m%d%H%M%S"),
                "lat": float(meta.get("GpsLatitude", "nan")),
                "lon": float(meta.get("GpsLongitude", "nan")),
                "rtk_flag": meta.get("RtkFlag", ""),
                "survey_mode": meta.get("SurveyingMode", ""),
                **{key: as_float(meta, key) for key in NUM_FIELDS},
            }
        )
    rows.sort(key=lambda r: r["time"])
    print(f"parsed: {len(rows)}")

    transformer = Transformer.from_crs("EPSG:4326", "EPSG:32633", always_xy=True)
    east_raw, north_raw = transformer.transform(
        [r["lon"] for r in rows], [r["lat"] for r in rows]
    )
    east = np.asarray(east_raw, dtype="float64")
    north = np.asarray(north_raw, dtype="float64")
    times = [r["time"] for r in rows]

    rel = np.array([r["RelativeAltitude"] for r in rows])
    absalt = np.array([r["AbsoluteAltitude"] for r in rows])
    pitch = np.array([r["GimbalPitchDegree"] for r in rows])
    roll = np.array([r["GimbalRollDegree"] for r in rows])
    gimbal_yaw = np.array([r["GimbalYawDegree"] for r in rows])
    speeds = np.array([math.hypot(r["FlightXSpeed"], r["FlightYSpeed"]) for r in rows])
    rtk_lon = np.array([r["RtkStdLon"] for r in rows])
    rtk_lat = np.array([r["RtkStdLat"] for r in rows])
    rtk_h = np.array([r["RtkStdHgt"] for r in rows])
    focal = float(np.nanmean([r["CalibratedFocalLength"] for r in rows]))

    print("\n" + "=" * 76)
    print("1. POSITIONING AND ATTITUDE QUALITY")
    print("=" * 76)
    print(f"  relative altitude   mean {rel.mean():.3f}  sd {rel.std():.3f}  "
          f"[{rel.min():.3f}, {rel.max():.3f}] m")
    print(f"  absolute altitude   mean {absalt.mean():.3f}  sd {absalt.std():.3f}  "
          f"[{absalt.min():.3f}, {absalt.max():.3f}] m")
    print(f"  gimbal pitch        mean {pitch.mean():.3f}  sd {pitch.std():.3f}  "
          f"[{pitch.min():.3f}, {pitch.max():.3f}] deg")
    roll_mean, roll_spread = circular_mean_deg(roll)
    print(f"  gimbal roll         circular mean {roll_mean:+.2f}  "
          f"circular sd {roll_spread:.2f} deg")
    print(f"  RTK std lon/lat/hgt {rtk_lon.mean():.4f} / {rtk_lat.mean():.4f} / "
          f"{rtk_h.mean():.4f} m")
    print(f"  RtkFlag             "
          f"{dict(collections.Counter(r['rtk_flag'] for r in rows))}"
          "   (50 = fixed, 34 = float; confirm against DJI docs)")
    print(f"  SurveyingMode       "
          f"{dict(collections.Counter(r['survey_mode'] for r in rows))}"
          "   (1 = surveying)")

    gsd = float(rel.mean()) / focal
    foot_side = IMAGE_W * gsd
    foot_along = IMAGE_H * gsd
    print("\n" + "=" * 76)
    print("2. GROUND RESOLUTION AND SINGLE-FRAME FOOTPRINT")
    print("=" * 76)
    print(f"  calibrated focal length  {focal:.1f} px")
    print(f"  GSD = height / focal = {rel.mean():.2f} / {focal:.1f} = "
          f"{gsd * 100:.3f} cm/px      (Pix4D report: 4.129 cm/px)")
    print(f"  footprint  across {foot_side:.1f} m  x  along {foot_along:.1f} m")

    step_e = np.diff(east)
    step_n = np.diff(north)
    headings = np.degrees(np.arctan2(step_e, step_n)) % 180.0
    axis_deg = float(np.median(headings))
    dev = np.abs(headings - axis_deg)
    dev = np.minimum(dev, 180.0 - dev)
    on_axis = dev < AXIS_TOLERANCE_DEG

    theta = math.radians(axis_deg)
    along = east * math.sin(theta) + north * math.cos(theta)
    cross = east * math.cos(theta) - north * math.sin(theta)

    print("\n" + "=" * 76)
    print("3. FLIGHT-LINE STRUCTURE")
    print("=" * 76)
    print(f"  flight axis (from track)      {axis_deg:.2f} deg")
    print(f"  steps within +-{AXIS_TOLERANCE_DEG:.0f} deg of axis  "
          f"{100 * on_axis.mean():.1f} %")
    print(f"  along-track span              {along.max() - along.min():.1f} m")
    print(f"  cross-track span              {cross.max() - cross.min():.1f} m")
    implied = (along.max() - along.min()) * (cross.max() - cross.min()) / 10000.0
    print(f"  area implied by track bbox    {implied:.2f} ha")

    # Photo k+1 belongs to the same line as photo k iff the step between them is
    # axis-aligned. Assigning run ids this way keeps every photo in exactly one
    # run (the naive version left the last photo in run 0, contaminating line 1).
    run_of = [0] * len(rows)
    for k, aligned in enumerate(on_axis):
        run_of[k + 1] = run_of[k] if aligned else run_of[k] + 1
    groups: dict[int, list[int]] = collections.defaultdict(list)
    for index, run_id in enumerate(run_of):
        groups[run_id].append(index)

    lines: list[dict] = []
    for _, members in sorted(groups.items()):
        if len(members) < MIN_LINE_PHOTOS:
            continue
        al = along[members]
        cr = cross[members]
        lines.append(
            {
                "members": members,
                "n": len(members),
                "length": float(al.max() - al.min()),
                "cross": float(np.median(cr)),
                "cross_sd": float(cr.std()),
                "t0": times[members[0]],
                "t1": times[members[-1]],
            }
        )
    lines.sort(key=lambda item: item["t0"])
    for index, line in enumerate(lines):
        for member in line["members"]:
            rows[member]["line"] = index

    print(f"\n  lines detected (axis-aligned runs, >= {MIN_LINE_PHOTOS} photos): "
          f"{len(lines)}")
    print(f"  {'#':>3} {'shots':>5} {'len_m':>8} {'cross_m':>9} {'sd_m':>6}"
          f"  {'from':>8} {'to':>8} {'gimbal_yaw':>11}")
    for index, line in enumerate(lines):
        members = line["members"]
        mean_yaw, _ = circular_mean_deg(gimbal_yaw[members])
        print(f"  {index + 1:>3} {line['n']:>5} {line['length']:>8.1f} "
              f"{line['cross']:>9.1f} {line['cross_sd']:>6.2f}  "
              f"{line['t0'].strftime('%H:%M:%S'):>8} "
              f"{line['t1'].strftime('%H:%M:%S'):>8} {mean_yaw:>11.1f}")

    centres = np.array([line["cross"] for line in lines])
    spacings = np.abs(np.diff(centres))
    spacings = spacings[spacings > 5.0] if spacings.size else spacings
    spacing = float(np.median(spacings)) if spacings.size else float("nan")
    print(f"\n  line spacing (median of adjacent lines) {spacing:.2f} m"
          + (f"   range [{spacings.min():.2f}, {spacings.max():.2f}]  n={spacings.size}"
             if spacings.size else ""))
    print(f"  total line length  {sum(line['length'] for line in lines):.0f} m")

    baselines: list[float] = []
    for line in lines:
        seq = sorted(line["members"], key=lambda i: along[i])
        for a, b in zip(seq, seq[1:], strict=False):
            baselines.append(float(math.hypot(east[b] - east[a], north[b] - north[a])))
    baseline_arr = np.array([value for value in baselines if 0.5 < value < 60.0])
    baseline = float(np.median(baseline_arr))

    print("\n" + "=" * 76)
    print("4. OVERLAP (measured, not planned)")
    print("=" * 76)
    print(f"  forward baseline   median {baseline:.2f} m  (n={baseline_arr.size})")
    print(f"  forward overlap    1 - {baseline:.2f}/{foot_along:.1f} = "
          f"{100 * (1 - baseline / foot_along):.1f} %    (plan 80 %)")
    if spacings.size:
        print(f"  side overlap       1 - {spacing:.2f}/{foot_side:.1f} = "
              f"{100 * (1 - spacing / foot_side):.1f} %    (plan 70 %)")

    intervals = np.array(
        [(b - a).total_seconds() for a, b in zip(times, times[1:], strict=False)]
    )
    span = (times[-1] - times[0]).total_seconds()
    print("\n" + "=" * 76)
    print("5. TIMING, SPEED AND INTERRUPTIONS")
    print("=" * 76)
    print(f"  first / last     {times[0]}  ->  {times[-1]}")
    print(f"  duration         {span / 60:.2f} min   mean interval {intervals.mean():.2f} s")
    print(f"  ground speed     mean {speeds.mean():.2f}  median {np.median(speeds):.2f}  "
          f"max {speeds.max():.2f} m/s")
    gaps = [
        (i, (times[i + 1] - times[i]).total_seconds())
        for i in range(len(times) - 1)
        if (times[i + 1] - times[i]).total_seconds() > 10
    ]
    print(f"  intervals > 10 s : {len(gaps)}")
    for i, secs in gaps:
        j = i + 1
        dist = float(math.hypot(east[j] - east[i], north[j] - north[i]))
        print(f"      {times[i].strftime('%H:%M:%S')} -> {times[j].strftime('%H:%M:%S')}"
              f"  {secs:.0f} s   transit {dist:.1f} m  ({dist / secs:.2f} m/s)")
        print(f"        before: line {rows[i].get('line', -1) + 1}  "
              f"gimbal yaw {gimbal_yaw[i]:+.1f}  alt {rel[i]:.2f}  speed {speeds[i]:.2f}")
        print(f"        after : line {rows[j].get('line', -1) + 1}  "
              f"gimbal yaw {gimbal_yaw[j]:+.1f}  alt {rel[j]:.2f}  speed {speeds[j]:.2f}")

    print("\n" + "=" * 76)
    print("6. DOES THE FLIGHT COVER THE FIELD?")
    print("=" * 76)
    field = load_field_vertices()
    if field is None:
        print("  boundary unavailable; skipping")
    else:
        fx, fy = field
        f_along = fx * math.sin(theta) + fy * math.cos(theta)
        f_cross = fx * math.cos(theta) - fy * math.sin(theta)
        print(f"  field extent along-track   {f_along.max() - f_along.min():.1f} m")
        print(f"  field extent cross-track   {f_cross.max() - f_cross.min():.1f} m")
        margins = {
            "left  (cross-)": f_cross.min() - (cross.min() - foot_side / 2),
            "right (cross+)": (cross.max() + foot_side / 2) - f_cross.max(),
            "start (along-)": f_along.min() - (along.min() - foot_along / 2),
            "end   (along+)": (along.max() + foot_along / 2) - f_along.max(),
        }
        for label, value in margins.items():
            print(f"  margin {label:16} {value:8.1f} m   "
                  f"{'OK' if value >= 0 else 'NOT COVERED'}")

    figure, axes = plt.subplots(1, 3, figsize=(16, 5.6), constrained_layout=True)
    cmap = plt.get_cmap("tab10")
    ax = axes[0]
    ax.plot(east, north, ".", color="lightgrey", markersize=1.0, zorder=0)
    for index, line in enumerate(lines):
        members = line["members"]
        colour = cmap(index % 10)
        ax.plot(east[members], north[members], "-", color=colour, linewidth=1.3)
        ax.plot(east[members], north[members], "o", color=colour, markersize=1.5)
    if field is not None:
        fx, fy = field
        ax.plot(fx, fy, "-", color="black", linewidth=1.4)
    ax.set_aspect("equal")
    ax.set_title(f"Flight path: {len(lines)} lines, {len(rows)} exposures", fontsize=10)
    ax.set_xlabel("Easting (m, UTM 33N)", fontsize=8)
    ax.set_ylabel("Northing (m, UTM 33N)", fontsize=8)
    ax.tick_params(labelsize=7)
    ax.grid(alpha=0.25, linewidth=0.5)

    ax = axes[1]
    ax.plot(times, rel, "-o", markersize=2, linewidth=0.9, color="#1f77b4")
    ax.axhline(rel.mean(), color="grey", linestyle="--", linewidth=0.8)
    ax.set_title("Relative altitude per exposure", fontsize=10)
    ax.set_ylabel("height above take-off (m)", fontsize=8)
    ax.tick_params(labelsize=7, axis="x", rotation=30)
    ax.grid(alpha=0.25, linewidth=0.5)

    ax = axes[2]
    ax.plot(times, speeds, "-o", markersize=2, linewidth=0.9, color="#d62728")
    ax.set_title("Ground speed per exposure", fontsize=10)
    ax.set_ylabel("speed (m/s)", fontsize=8)
    ax.tick_params(labelsize=7, axis="x", rotation=30)
    ax.grid(alpha=0.25, linewidth=0.5)

    figure.suptitle(
        "M3M flight-path confirmation — every value derived from the captures' own DJI XMP",
        fontsize=10,
    )
    OUT_FIG.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(OUT_FIG, dpi=170, bbox_inches="tight")
    plt.close(figure)
    print(f"\nfigure: {OUT_FIG}")

    # Per-image table backing the report's claim that every intermediate value can
    # be checked line by line.
    columns = (
        "group_id", "datetime", "latitude", "longitude", "easting_utm33n",
        "northing_utm33n", "relative_altitude_m", "absolute_altitude_m",
        "gimbal_pitch_deg", "gimbal_roll_deg", "gimbal_yaw_deg",
        "ground_speed_ms", "rtk_flag", "rtk_std_lon_m", "rtk_std_lat_m",
        "rtk_std_hgt_m", "surveying_mode", "calibrated_focal_length_px",
        "along_track_m", "cross_track_m", "flight_line",
    )
    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    with OUT_CSV.open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns)
        writer.writeheader()
        for index, row in enumerate(rows):
            writer.writerow(
                {
                    "group_id": row["gid"],
                    "datetime": row["time"].strftime("%Y-%m-%d %H:%M:%S"),
                    "latitude": f"{row['lat']:.9f}",
                    "longitude": f"{row['lon']:.9f}",
                    "easting_utm33n": f"{east[index]:.3f}",
                    "northing_utm33n": f"{north[index]:.3f}",
                    "relative_altitude_m": f"{row['RelativeAltitude']:.3f}",
                    "absolute_altitude_m": f"{row['AbsoluteAltitude']:.3f}",
                    "gimbal_pitch_deg": f"{row['GimbalPitchDegree']:.3f}",
                    "gimbal_roll_deg": f"{row['GimbalRollDegree']:.3f}",
                    "gimbal_yaw_deg": f"{row['GimbalYawDegree']:.3f}",
                    "ground_speed_ms": f"{speeds[index]:.3f}",
                    "rtk_flag": row["rtk_flag"],
                    "rtk_std_lon_m": f"{row['RtkStdLon']:.5f}",
                    "rtk_std_lat_m": f"{row['RtkStdLat']:.5f}",
                    "rtk_std_hgt_m": f"{row['RtkStdHgt']:.5f}",
                    "surveying_mode": row["survey_mode"],
                    "calibrated_focal_length_px": f"{row['CalibratedFocalLength']:.1f}",
                    "along_track_m": f"{along[index]:.3f}",
                    "cross_track_m": f"{cross[index]:.3f}",
                    "flight_line": row.get("line", ""),
                }
            )
    print(f"metadata table: {OUT_CSV}  ({len(rows)} rows)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
