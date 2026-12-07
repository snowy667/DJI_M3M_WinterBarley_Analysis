"""Corrected inventory of the M3M winter-barley dataset.

Two bugs in the first attempt, both fixed here:
  1. The band alternation had no `$` anchor, so `_MS_RE` matched as band `R`.
  2. It walked the whole root, so the 10 RGB copies in Image_Annotations collided
     with the real capture groups and looked like duplicates.
"""

from __future__ import annotations

import collections
import re
from datetime import datetime
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

try:
    from ._paths import DATASET_DIR
except ImportError:
    from _paths import DATASET_DIR

ROOT = DATASET_DIR.parent
DATASET = DATASET_DIR / "90m_RGBMSP_RTK_Overlap7080" / "Dataset"
PANEL = DATASET_DIR / "90m_RGBMSP_RTK_Overlap7080" / "Reflectance_Panel"
ANNOT = DATASET_DIR / "Image_Annotations"

# Anchored; longer band tokens first so nothing is matched by prefix.
FILENAME = re.compile(
    r"^DJI_(\d{8})(\d{6})_(\d{4})_(?:(MS_(NIR|RE|G|R))|(D))$", re.IGNORECASE
)


def human(size: float) -> str:
    """将内部波段或文件类型代码转换为便于人工审查的名称。"""
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} GB"


def parse(directory: Path) -> tuple[dict[str, dict[str, Path]], dict[str, str], list[Path]]:
    """解析数据集文件名，识别拍摄组、相机和波段信息并返回结构化记录。"""
    groups: dict[str, dict[str, Path]] = collections.defaultdict(dict)
    stamps: dict[str, str] = {}
    unmatched: list[Path] = []
    for path in sorted(directory.iterdir()):
        if not path.is_file():
            continue
        m = FILENAME.match(path.stem)
        if not m:
            unmatched.append(path)
            continue
        gid, stamp = m.group(3), m.group(1) + m.group(2)
        kind = "RGB" if m.group(6) else m.group(5).upper()
        if kind in groups[gid]:
            print(f"  !! GENUINE DUPLICATE {kind} in group {gid}")
        groups[gid][kind] = path
        stamps[gid] = stamp
    return dict(groups), stamps, unmatched


def report_groups(name: str, groups: dict[str, dict[str, Path]], expected: set[str]) -> None:
    """按拍摄组汇总各波段数量，标出缺失、重复或组成不完整的组。"""
    print(f"\n--- {name} ---")
    print(f"  groups: {len(groups):,}")
    complete = 0
    problems = []
    for gid in sorted(groups):
        missing = sorted(expected - set(groups[gid]))
        if missing:
            problems.append((gid, missing))
        else:
            complete += 1
    print(f"  complete: {complete:,} / {len(groups):,}")
    if problems:
        for gid, missing in problems[:15]:
            print(f"      {gid}: missing {', '.join(missing)}")
    else:
        print("  no missing bands")


def main() -> int:
    """扫描输入数据目录并输出影像清单、分组统计和异常报告。"""
    print("=" * 78)
    print(f"ROOT: {ROOT}")
    files = [p for p in ROOT.rglob("*") if p.is_file()]
    print(f"all files under root: {len(files):,}  ({human(sum(p.stat().st_size for p in files))})")

    print("\n--- directory breakdown ---")
    per_dir: dict[Path, list[Path]] = collections.defaultdict(list)
    for p in files:
        per_dir[p.parent].append(p)
    for d in sorted(per_dir):
        print(f"  {str(d.relative_to(ROOT)):<62} {len(per_dir[d]):>5}")

    print("\n--- non-imagery files ---")
    for p in files:
        if p.suffix.upper() not in {".TIF", ".JPG", ".JPEG"}:
            print(f"  {p.relative_to(ROOT)}   {human(p.stat().st_size)}")

    ds_groups, ds_stamps, ds_unmatched = parse(DATASET)
    report_groups("Dataset/ (main capture set)", ds_groups, {"RGB", "G", "R", "RE", "NIR"})
    if ds_unmatched:
        print(f"  unmatched in Dataset/: {len(ds_unmatched)}")
        for p in ds_unmatched[:10]:
            print(f"      {p.name}")

    pn_groups, _, pn_unmatched = parse(PANEL)
    print("\n--- Reflectance_Panel/ ---")
    for path in sorted(PANEL.iterdir()):
        if path.is_file():
            print(f"  {path.name:<50} {human(path.stat().st_size)}")
    if pn_unmatched:
        print(f"  (unmatched by pattern: {len(pn_unmatched)})")

    an_groups, an_stamps, _ = parse(ANNOT)
    print("\n--- Image_Annotations/ (Pix4D annotation attachments) ---")
    print(f"  files parsed as capture frames: {sum(len(v) for v in an_groups.values())}")
    print("  cross-check against Dataset/ group ids:")
    for gid in sorted(an_groups):
        in_ds = gid in ds_groups
        print(f"      group {gid}: present in Dataset/ = {in_ds}")
    print("  -> these are COPIES of selected frames, not extra captures")

    print("\n--- counts vs published description ---")
    ms = sum(1 for g in ds_groups.values() for k in g if k != "RGB")
    rgb = sum(1 for g in ds_groups.values() for k in g if k == "RGB")
    print(f"  Dataset/ multispectral : {ms:,}   (description: 1236)")
    print(f"  Dataset/ RGB           : {rgb:,}   (description: 309)")
    print(f"  bands per group        : {ms / max(1, len(ds_groups)):.3f}")

    print("\n--- acquisition timeline (flight-line structure) ---")
    stamps = {gid: datetime.strptime(s, "%Y%m%d%H%M%S") for gid, s in ds_stamps.items()}
    ordered = sorted(stamps.values())
    print(f"  first : {ordered[0]}")
    print(f"  last  : {ordered[-1]}")
    span = (ordered[-1] - ordered[0]).total_seconds()
    print(f"  span  : {span/60:.2f} min over {len(ordered)} shots "
          f"(mean interval {span/max(1,len(ordered)-1):.2f} s)")
    gaps = [
        (ordered[i], ordered[i + 1], (ordered[i + 1] - ordered[i]).total_seconds())
        for i in range(len(ordered) - 1)
        if (ordered[i + 1] - ordered[i]).total_seconds() > 10
    ]
    print(f"  gaps > 10 s : {len(gaps)}")
    for a, b, secs in gaps:
        print(f"      {a.time()} -> {b.time()}   {secs:.0f} s")

    print("\n--- group-id continuity ---")
    ids = sorted(int(g) for g in ds_groups)
    expected_ids = set(range(1, max(ids) + 1))
    missing_ids = sorted(expected_ids - set(ids))
    print(f"  id range      : {min(ids)} .. {max(ids)}  ({len(ids)} present)")
    print(f"  missing ids   : {missing_ids if missing_ids else 'none'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
