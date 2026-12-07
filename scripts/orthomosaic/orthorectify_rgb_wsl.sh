#!/usr/bin/env bash
set -euo pipefail
# 使用309张RGB原片独立重建；工作副本及输出目录相对于本脚本所在工程。
script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
project_root="$(cd -- "$script_dir/../.." && pwd)"
dataset_dir="${M3M_DATASET_DIR:-$project_root/data/raw/M3M_WinterBarley_Dataset/M3M_WinterBarley_Dataset}"
if [[ "$dataset_dir" != /* ]]; then dataset_dir="$project_root/$dataset_dir"; fi
src="$dataset_dir/90m_RGBMSP_RTK_Overlap7080/Dataset"
work_base="${M3M_WSL_WORK_DIR:-$HOME/.cache}"
if [[ "$work_base" != /* ]]; then work_base="$project_root/$work_base"; fi
project="$work_base/m3m_rgb_odm"
deliver="$project_root/outputs/rgb_orthomosaic"
mkdir -p "$project/winterbarley_rgb/images" "$deliver"
cp -n "$src"/*_D.JPG "$project/winterbarley_rgb/images/"
count=$(find "$project/winterbarley_rgb/images" -maxdepth 1 -name '*_D.JPG' | wc -l)
[[ "$count" -eq 309 ]] || { echo "Expected 309 RGB images, found $count"; exit 2; }
# 平坦农田先生成快速正射，使用稀疏重建地表；后续独立核查配准与局部形变。
docker run --rm --name m3m-rgb-ortho --memory=12g \
  -v "$project:/datasets" opendronemap/odm:latest winterbarley_rgb \
  --project-path /datasets --max-concurrency 4 --feature-quality medium \
  --matcher-neighbors 8 --use-hybrid-bundle-adjustment --fast-orthophoto \
  --skip-3dmodel --orthophoto-resolution 5 --orthophoto-compression DEFLATE \
  2>&1 | tee "$deliver/odm_rgb_processing.log"
cp "$project/winterbarley_rgb/odm_orthophoto/odm_orthophoto.tif" "$deliver/winterbarley_rgb_orthomosaic_5cm.tif"
cp -a "$project/winterbarley_rgb/odm_report" "$deliver/"
echo 'RGB_ORTHO_COMPLETE'
