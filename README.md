# DJI M3M Winter Barley Multispectral Analysis

基于 DJI Mavic 3 Multispectral（M3M）冬季大麦航拍数据开展多光谱影像处理与空间分析。已完成数据审查、近似辐射校正、正射影像质量检查、植被指数及代理指标实验、相对氮营养风险分析和变量施氮情景计算。项目仍处于阶段性研究，不能视为已完成生物量或产量实测预测。

## 已完成工作

### 数据审查与项目准备

- 盘点航拍数据，识别出 309 组多光谱拍摄记录，共 1,236 张波段影像。
- 确认多光谱波段为 Green、Red、Red Edge 和 NIR；没有独立 Blue 波段。
- 检查研究区边界及影像元数据，建立处理代码结构。

### 辐射校正、正射重建与质量检查

- `audit_dataset.py`：检查数据组完整性及波段文件。
- `src/m3m/radiometric.py`、`main.py`：读取 DJI XMP 参数，按暗角、黑电平、曝光/增益、波段增益及 DLS 辐照度进行信号校正，并以 NIR 反射率板估算共用反射率尺度。
- `scripts/orthomosaic/prepare_odm_inputs.py`、`scripts/orthomosaic/orthorectify_wsl.sh`：准备 ODM 工作副本并调用 WSL/OpenDroneMap 完成正射重建流程。少量 NoData 填补仅作用于工作副本。
- 研究脚本已按阶段归档在 `scripts/` 子目录；分类和文件交接关系见 `scripts/README.md`。
- 输出四个光谱波段及 Alpha 透明度波段的 GeoTIFF 正射影像；当前成果约为 5 cm 像元、EPSG:32633。
- 检查修复前后影像的有效值、覆盖范围及共同网格差异，并生成质量统计文件。

### 植被指数与相对分区

- 使用修复后的正射影像计算 NDVI、NDRE 和 EVI2，并统计有效像元数、均值、标准差、中位数、P95 及范围。
- 按田块内分位数生成五级相对分区、面积统计表及分布图。
- 当前三个指数的统计使用共同有效掩膜，共 43,080,137 个像元。

### 相对代理指标对照实验

- 将各指数转换为田块内百分位秩，比较四种等权方案：NDVI+NDRE、NDVI+EVI2、EVI2+NDRE，以及 NDVI+NDRE+EVI2。
- 输出连续代理分数栅格、五分位等级栅格、统计表和对照图。
- 使用 Spearman 相关、五分位同级比例及低/高等级 Jaccard 指数比较方案；基于共同有效区域的 43,080,137 个像元进行统计。
- 这些指标描述方案之间的空间一致性，不表示对生物量或产量的预测精度。

### 相对风险与背景核查

- 以20米网格NDRE及EVI2开展相对异常筛查、Moran空间分析、阈值敏感性及风险分区。
- 重建RGB正射，开展候选网格配准核查、田边排除、人工背景掩膜及定位敏感性分析。

### 变量施氮情景计算

- `scripts/context_audits/audit_field_soil.py`、`scripts/context_audits/audit_previous_crop.py`核查官方土壤图与2023年前茬申报记录。
- `src/m3m/prescription.py`提供可复用的基准量、NDRE调整、总量平衡、邻域插值及成本函数。
- `scripts/prescription/build_nitrogen_prescription.py`输出331格处方、88格插值权重、用量及敏感性表和通用GIS文件。
- 复现方法、参数来源及单位见 `data_notes/prescription.md`；默认配置为 `data_notes/scenario.json`。当前是一组2024年春季单期演示，设备导入尚未验证。

### 本地交互式处方平台

- 完成平台依赖安装后，双击项目根目录 `Visualization.cmd`，或运行 `.venv/Scripts/python.exe -m streamlit run app/streamlit_app.py --server.address 127.0.0.1 --server.port 8501 --server.headless false`。项目配置已关闭首次启动的 Email 提示，命令会直接启动并打开本地网页。
- 支持氮预算或直接N₀输入、k/d和预算模式调整、产品与成本输入，并复用原Python处方引擎动态计算。
- 多光谱显示四波段、两个假彩色组合和配准RGB；植被指数显示NDVI/NDRE/EVI2；长势显示连续代理分数及原五级图。
- 区域查询支持风险等级和多网格选择，按实际田内面积汇总；管理建议模块根据覆盖、长势和影像核查证据生成优先级、依据与行动，可导出CSV/JSON/Markdown。
- 处方地图可切换施氮率、调整比例、原风险和赋值来源；可按编号查看网格及88格的插值源。
- 提供均匀、直接比例和总量平衡对照，以及方案固定比较、CSV/GeoJSON/参数及求解记录下载。
- 当前可选影像仅2024年4月5日春季一期；自定义模式保留未知管理输入为空。平台依赖见 `requirements-platform.txt`，测试依赖见 `requirements-platform-dev.txt`；用户手册、功能测试报告、部署指南见 `docs/platform/`。入口说明见 `app/README.md`。

## 主要代码

| 文件 | 用途 |
| --- | --- |
| `audit_dataset.py` | 航拍数据和波段文件审查 |
| `main.py`、`src/m3m/radiometric.py` | 近似辐射校正 |
| `src/m3m/io.py` | 读取栅格、边界及 DJI XMP 元数据 |
| `scripts/orthomosaic/prepare_odm_inputs.py` | 准备 ODM 工作副本并记录填补审计信息 |
| `scripts/orthomosaic/orthorectify_wsl.sh` | 启动 WSL/OpenDroneMap 多光谱正射处理 |
| `scripts/quality_control/assess_orthomosaic.py`、`scripts/quality_control/compare_repair_results.py` | 正射影像质量检查及修复前后比较 |
| `scripts/vegetation_indices/calculate_vegetation_indices.py` | 计算 NDVI、NDRE、EVI2 及统计量 |
| `scripts/vegetation_indices/map_vegetation_indices.py` | 生成指数五分位分类栅格、面积表和分布图 |
| `scripts/vegetation_indices/compare_vegetation_indices.py` | 比较指数间相关性和等级一致性 |
| `scripts/proxy_indicators/compare_proxy_indicators.py` | 生成并比较四种相对代理指标方案 |

## 数据与本地结果

工程代码中的项目目录会根据脚本位置自动解析，不依赖固定盘符。原始航拍数据未包含在本交付目录；默认请将数据解压到 `data/raw/M3M_WinterBarley_Dataset/M3M_WinterBarley_Dataset/`，其中包含 `boundary.gpkg`、`90m_RGBMSP_RTK_Overlap7080/` 等资料。数据存放在其他位置时，可设置 `M3M_DATASET_DIR` 指向该内层数据目录。处理结果、栅格和报告写入工程根目录下的 `outputs/`。`.gitignore` 排除了 `data/`、`outputs/` 以及大型影像文件，因此 GitHub 仓库主要保存代码，不包含原始数据、完整正射影像或报告附件。

克隆项目后，按上述相对目录准备原始数据，并安装 Python 地理空间依赖及 WSL/OpenDroneMap 环境。WSL 重建工作副本默认写入当前用户缓存；可用 `M3M_WSL_WORK_DIR` 指定缓存父目录，相对值按工程根目录解析。平台版本见 `requirements-platform.txt`，重算研究成果的补充依赖见 `requirements-research.txt`。全量辐射处理可从工程根目录运行 `python main.py`；试跑部分航拍组可运行 `python main.py --limit 2`。研究脚本的阶段目录、输入输出交接和运行方式见 `scripts/README.md`。

## 方法限制与未完成事项

1. **反射率是近似结果。** 当前流程以 NIR 白板估算共用尺度；白板 ROI 和饱和阈值仍需验证，且没有对每个波段完成独立地面反射率校准。因此不应将输出描述为经全面地面验证的绝对反射率。
2. **Green 波段存在饱和问题。** Green 白板 ROI 饱和，无法可靠估计 Green 波段独立不确定度；因此 GNDVI 不纳入当前正式指数统计与代理指标实验。`outputs/indices/` 中可能留有早期试算文件，应以当前统计表和报告纳入的 NDVI、NDRE、EVI2 为准。
3. **指数误差传播仍受输入数据限制。** 各波段独立不确定度及波段间协方差没有全部可靠获得；因此已有估算不能替代完整、独立验证的指数不确定度评估，尤其不能为 GNDVI 给出可靠传播结果。
4. **缺少田间实测真值。** 目前没有与影像像元或分区配对的实测生物量、LAI 或产量样本；无法训练并验证监督模型，也不能报告有意义的预测 R²、RMSE 或 MAE。代理分数仅表示同一田块、同一影像日期内的相对植被差异。
5. **代理分区不是农学阈值。** 指数秩等权是透明的经验方案，不是由样本拟合的权重；五分位等级是田内相对等级，不能直接解释为固定长势等级、施肥量或产量等级。
6. **几何精度验证有限。** ODM 重建和影像间网格比较不等于独立绝对定位精度验证；目前没有独立测量的地面控制点用于全面评估绝对平面误差。
7. **时相与环境变量有限。** 当前分析针对2024年4月5日单期航拍；已补土壤宽分类与前茬公开记录，仍缺田内实测供氮和完整管理记录。
8. **处方与成本属于情景计算。** 已输出参数化变量施氮及材料/作业成本比较并集成至本地交互平台，尚无施氮响应、产量收益与设备执行验证。多季节影像和实测管理输入仍待补充。

## 后续工作方向

- 获取并整理可与影像空间配对的田间生物量、LAI 或产量样本。
- 在具备可靠波段不确定度及协方差数据后，开展完整的植被指数误差传播。
- 获取独立控制点或参考数据，补充绝对定位精度验证。
- 在有足够验证数据后，再评估生物量/产量模型及处方分区的有效性。

## 结项交付与复现

1. Windows 安装 Python 3.12 后，先按 README_DEPLOYMENT.md 创建环境并安装依赖，再双击 `Visualization.cmd` 启动平台。
2. 运行自动化测试时先安装 requirements-platform-dev.txt，再在工程目录运行 python -m pytest tests -q。测试和浏览器核验记录见 docs/验收记录.md。
3. 重算研究成果前，在原始资料位置上配置 src/m3m/config.py 和研究脚本路径。scripts 依次覆盖数据盘点、ODM 重建、指数和代理比较、风险核查、处方及平台资源重建。WSL 和 OpenDroneMap 单独安装。
4. 默认情景的预算、参数和假设见 data_notes/scenario.json。app/data 保存预生成发布资源。研究归档保存在原工程，发布包不依赖其中的原始影像和中间成果。
5. 代码目录按平台运行与研究复现入口整理；研究脚本按处理阶段分目录保存。旧部署副本、空占位模块、缓存和原始影像未纳入。
