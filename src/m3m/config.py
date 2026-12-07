from os import environ
from pathlib import Path

project_dir = Path(__file__).resolve().parents[2]
_dataset_setting = environ.get("M3M_DATASET_DIR")
dataset_dir = Path(_dataset_setting).expanduser() if _dataset_setting else (
    project_dir / "data" / "raw" / "M3M_WinterBarley_Dataset" / "M3M_WinterBarley_Dataset"
)
if not dataset_dir.is_absolute():
    dataset_dir = project_dir / dataset_dir

img_dir = dataset_dir / "90m_RGBMSP_RTK_Overlap7080" / "Dataset"
boundary_path = dataset_dir / "boundary.gpkg"
annotation_path = dataset_dir / "Image_Annotations"
panel_dir = dataset_dir / "90m_RGBMSP_RTK_Overlap7080" / "Reflectance_Panel"

panel_reflectance = {
    "G": 0.493,
    "R": 0.494,
    "RE": 0.494,
    "NIR": 0.493,
}
