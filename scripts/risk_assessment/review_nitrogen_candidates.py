"""生成候选网格附近原始 RGB 的人工核查图。"""

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from PIL import Image


ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "outputs/nitrogen_risk"
RGB_DIR = ROOT.parent / "M3M_WinterBarley_Dataset/M3M_WinterBarley_Dataset/90m_RGBMSP_RTK_Overlap7080/Dataset"
plt.rcParams.update({"font.sans-serif": ["Microsoft YaHei", "SimHei", "DejaVu Sans"], "axes.unicode_minus": False})


def main() -> None:
    """按候选网格编号从已配准RGB正射中裁切局部图，生成供人工核查的图版。"""
    table = pd.read_csv(OUT / "tables/candidate_review_list.csv")
    low = table[table.signed_deviation < 0].sort_values("signed_deviation").head(3)
    high = table[table.signed_deviation > 0].sort_values("signed_deviation", ascending=False).head(3)
    selected = pd.concat([low, high]).copy()
    fig, axes = plt.subplots(2, 3, figsize=(13, 8.8), constrained_layout=True)
    for ax, (_, row) in zip(axes.flat, selected.iterrows()):
        path = RGB_DIR / row.nearby_rgb_filename
        with Image.open(path) as image:
            image.thumbnail((1400, 1050))
            ax.imshow(image)
        side = "低值端" if row.signed_deviation < 0 else "高值端"
        group = path.stem.split("_")[-2]
        ax.set_title(f"网格 {int(row.region_id)}  {side}\n附近 RGB 编号 {group}；曝光点距中心 {row.camera_to_grid_center_m:.1f} m", fontsize=11)
        ax.axis("off")
    for ax in list(axes.flat)[len(selected):]:
        ax.axis("off")
    fig.suptitle("原始 RGB 目视上下文  尚未正射配准，目标网格未精确定位", fontsize=15)
    fig.savefig(OUT / "figures/rgb_candidate_context.png", dpi=190)
    plt.close(fig)
    selected["review_scope"] = "已列出邻近曝光供查看；未建立目标格的像元级对应"
    selected.to_csv(OUT / "tables/rgb_context_index.csv", index=False, encoding="utf-8-sig")
    print(f"生成 {len(selected)} 张 RGB 上下文图：{OUT / 'figures/rgb_candidate_context.png'}")


if __name__ == "__main__":
    main()
