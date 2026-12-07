# 研究脚本目录与处理顺序

本目录按用途和处理阶段归档。多数脚本是**独立命令行工具**，不是由一个总脚本自动串行调用；前一步把文件写入 `outputs/`，下一步再从那里读取。运行 Python 脚本时请从工程根目录启动。共享路径配置在本目录的 `_paths.py`。

## 主处理链与文件交接

| 阶段 | 入口代码 | 读取什么 | 主要交接结果 |
| --- | --- | --- | --- |
| 逐张影像辐射处理 | 工程根目录 `main.py`；算法在 `src/m3m/radiometric.py` | 原始多光谱影像、DJI XMP、反射率板 | `outputs/radiometric_full_approx/` 中校正后的单波段影像和处理清单 |
| 多光谱正射重建 | `orthomosaic/orthorectify_wsl.sh` | 上述校正影像及原始照片元数据 | `outputs/orthomosaic/` 中的多波段正射影像 |
| 植被指数 | `vegetation_indices/calculate_vegetation_indices.py` | 正射影像、田块边界 | `outputs/indices/` 中的 NDVI、NDRE、EVI2 栅格及统计 |
| 指数相对分区 | `vegetation_indices/map_vegetation_indices.py` | 指数栅格 | 指数五级相对分区、面积表和图件 |
| 代理指标 | `proxy_indicators/compare_proxy_indicators.py`、`proxy_indicators/analyze_proxy_regions.py` | 指数栅格及代理分数结果 | 代理分数比较结果、约 20 m 网格统计，供风险分析和平台使用 |
| 风险评估与分区 | `risk_assessment/analyze_nitrogen_risk.py`、`risk_assessment/analyze_rgb_interference.py`、`risk_assessment/build_risk_zoning.py` | 指数、网格统计和 RGB 核查结果 | `outputs/risk_zoning/` 中的风险分区表和网格矢量 |
| 施氮处方 | `prescription/build_nitrogen_prescription.py` | 风险分区、处方情景参数 | 逐格处方、插值来源、用量和 GIS 导出；算法在 `src/m3m/prescription.py` |
| 平台资源准备 | `platform/prepare_platform_data.py`、`platform/prepare_platform_layers.py` | 风险网格、代理指标和影像/指数成果 | `app/data/` 中的平台 GeoJSON、预览图层和清单 |
| 平台展示 | 工程根目录 `Visualization.cmd` | `app/data/` 中已准备好的资源 | 启动网页；不重算上述研究流程 |

RGB 正射由 `orthomosaic/orthorectify_rgb_wsl.sh` 独立重建，是 RGB 核查的辅助分支。`prescription/analyze_prescription_stability.py` 会复用处方算法比较多组参数下的空间稳定性，不是处方生成的前置步骤。

## 子目录内容

- `orthomosaic/`：ODM 输入修补工具、四波段多光谱正射脚本和独立 RGB 正射脚本。
- `vegetation_indices/`：指数计算、五级分区以及指数间对照。
- `proxy_indicators/`：代理指标方案比较、网格汇总和可选的代理模型试验。代理模型的目标是代理分数，不是实测产量。
- `risk_assessment/`：NDRE 相对风险、RGB 背景/掩膜核查、候选网格复核和风险分区。
- `prescription/`：逐格处方导出及参数空间稳定性分析。
- `platform/`：将研究结果打包成网页资源，以及可选端口的 PowerShell 启动器。
- `quality_control/`：数据清点、航迹/配准检查、正射质量检查、修复前后比较和分位数算法验证。
- `context_audits/`：官方土壤图和前茬申报资料核查。这些是补充背景证据，不会自动推导田间实测供氮量。

## 运行方式

例如，从工程根目录调用某个 Python 脚本：

```powershell
.\.venv\Scripts\python.exe scripts\risk_assessment\analyze_nitrogen_risk.py --help
```

正射重建脚本需要 WSL、Docker 和 OpenDroneMap 环境，在 WSL 中从工程目录执行：

```bash
bash scripts/orthomosaic/orthorectify_wsl.sh
```

脚本参数和输入文件要求以对应脚本的 `--help` 及其说明为准。土壤、前茬、RGB 和质量检查脚本是核查/支线工具，不必都按主链顺序运行。
