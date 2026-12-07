# 变量施氮计算说明

入口：项目环境运行 `scripts/prescription/build_nitrogen_prescription.py`。默认参数在 `data_notes/scenario.json`，计算函数在 `src/m3m/prescription.py`，可直接复用。

请先在工程目录根目录打开 PowerShell，再运行：

```powershell
.\.venv\Scripts\python.exe scripts/prescription/build_nitrogen_prescription.py
# 修改输入时另设输出目录，避免覆盖默认报告引用的结果
.\.venv\Scripts\python.exe scripts/prescription/build_nitrogen_prescription.py --n0 90 --k 0.25 --max-adjustment 0.1 --output outputs/prescription_alt
.\.venv\Scripts\python.exe -m unittest discover -s tests -p test_prescription_scenarios.py -v
```

## 输入和默认参数

使用2024年4月5日冬大麦EC30单期数据。NDRE是营养状况相关的光谱代理，调整方向为低NDRE增加、高NDRE减少的补偿式情景，没有本田块NDRE与施氮响应标定。

土壤宽分类为轻质土；2023年青贮玉米申报地块覆盖研究田块98.68895%，尚未以农场记录核实，余下1.31%未知。原有土壤、前茬审计文件保留在对应目录。

默认预算采用参考产量7 t/ha对应需求180 kg N/ha、LELF 2024冬大麦前茬玉米可计入区域Nmin 50。演示已施氮量60、其他扣减0，得到N0=70。这两个扣减输入是明确的情景选择，不是对缺失记录的事实填零。预算敏感性包括已施氮0/40/60/80和其他扣减0/20；实际田块数据在JSON中仍保留null。

默认k=0.5，调整上限±20%；主模式equal_total，另输出raw_ratio对照。肥料含氮比例0.46、产品价0.50 EUR/kg、均匀/变量作业费10/15 EUR/ha均为演示参数；价格敏感性0.30/0.50/0.70。没有产量或品质响应数据，不计算收益率。

## 公式与邻格规则

1. N0=max(0,作物参考需求+产量调整−区域Nmin可计入值−其他扣减−已施氮量)。Nmin不是整个生育期全部供氮，其他扣减需避免重复计入。
2. NDRE_ref=243个原合格格NDRE中位数的中位数=0.3225945830；q_j=(NDRE_ref−NDRE_j)/NDRE_ref。
3. 原合格格Δ_j=clip(k q_j+c,−d,+d)。raw_ratio取c=0，equal_total求c使全田Σ(area_ha_i Δ_i)=0；面积包括所有插值格，因此插值后仍守恒，且不突破调整上限。
4. 243个原合格格为唯一源。灰格先找切比雪夫距离1的八邻域；无源时扩大到第一个有源的环。87格使用第1圈，931号使用第2圈。每个源权重w_gj=源valid_area_m2/所选源valid_area_m2之和，灰格率N_g=Σw_gj N_j。没有递归使用插值格。
5. 高端蓝框是参照标记，不是独立施氮类别；每个邻格按它的实际计算率参与加权。原风险标签保留，灰格assignment_method始终为neighbor_interpolation。
6. 原覆盖率分母是完整400×400像元网格，约400 m²，覆盖率低可能来自田界切割。影像有效面积用于源权重，不用于缩减目标格施氮率。
7. 每格施氮量kg N=rate_kg_n_ha×field_area_m2/10000；field_area_m2为网格与原boundary.gpkg相交的面积。边格不能按完整400 m²计算。等效整格率=田内面积/完整网格面积×田内施氮率；该量不是田内率，也不是kg总量。
8. 肥料产品率kg/ha=施氮率/产品含氮质量分数；产品量kg=氮量/含氮质量分数。材料成本=产品量×单价，作业成本=田块面积ha×作业费EUR/ha。成本差=变量总成本−均匀总成本。

## 平衡偏移量的数值求解

令原合格格 raw_j=k q_j、M=max_j|raw_j|。对每个候选c，先计算源格限幅调整clip(raw_j+c,−d,+d)，再通过同一邻格矩阵W得到所有331格的Δ_i(c)。目标残差为E_N(c)=N0×Σ_i area_ha_i Δ_i(c)，单位kg N。

初始区间为[−(M+2), +(M+2)]。当前0≤d<1、权重非负，端点分别使全部源格达到−d和+d，包围零残差解。先检查c=0；未满足容差时进行二分。中点残差>0则收缩上界，否则收缩下界。绝对预算残差≤balance_tolerance_kg_n即返回该次试算的c；最多balance_max_iterations次，仍未达到容差或浮点数无法继续细分则显式报错。

默认绝对容差为1e-8 kg N，最大迭代90次。主设置k=0.5、d=0.20的初始区间为[−2.147835165816, 2.147835165816]；实际37次即满足容差，c=−0.007788453200788。求解残差为−2.526654e-9 kg N，按全部网格氮量复核的差为−2.526576e-9 kg N，末位差来自浮点求和。数值容差不代表农学验证精度。

敏感性对k=0.25/0.5/1.0与d=0.10/0.20的全部6种组合分别计算raw_ratio与equal_total两模式，共12组结果；6个平衡组均达到容差。主报告见项目 outputs/reports 目录中的反馈完善版实验报告。

## 交付文件

输出在 `outputs/prescription`，先看README.md。

- figures/prescription_overview.png：主图及赋值来源。
- tables/prescription_grid_details.csv：逐格NDRE、原风险、田内面积、率、总量、插值来源及背景备注。
- tables/neighbor_interpolation_weights.csv：每一对灰格与源格的权重和贡献。
- tables/risk_and_interpolation_totals.csv：分区面积与总量。
- tables/coefficient_sensitivity.csv、baseline_budget_sensitivity.csv、cost_scenarios.csv：敏感性与成本对照。
- tables/balance_solver_diagnostics.csv：6组平衡模式的初始与最终区间、实际迭代次数、偏移c、容差及残差。
- tables/balance_solver_trace.csv：主设置每次二分试算的区间、中点与预算残差。
- vectors/prescription_20m.gpkg和WGS84 GeoJSON：裁剪后的田内处方网格；rasters/*为20米网格GeoTIFF。GeoTIFF边缘像元值只适用于田界内，计量应使用裁剪矢量面积。
- vectors/prescription_shapefile_wgs84.zip：通用GIS交换包，字段rate是肥料产品kg/ha，N_kg_ha是纯氮kg N/ha，不能混用。
- platform_dataset_manifest.json：平台可读取的数据入口；scenario_resolved.json记录输入来源和假设。
- validation_checks.json：面积分割、88格插值权重、总量、栅格回读一致性检查。

## DJI格式边界

已输出通用Shapefile/GeoJSON/GeoTIFF，未取得当前目标机型与APP的第三方处方字段规范，也没有进行遥控器导入。DJI官方说明的是SmartFarm生成后共享或下载专用文件的流程；不能把通用GIS包直接宣称为设备可执行处方。设备导入适配需在明确机型和APP后单独验证。当前输出不包含航线、飞行速度、流量控制或可执行任务。

官方资料链接保存在scenario.json。报告的生成临时代码在最终文档检查后删除，计算代码保留。
# 空间稳定性补充 2026年11月2日

使用项目Python运行 `scripts/prescription/analyze_prescription_stability.py`，结果写入
`outputs/prescription/spatial_stability`。主情景保持k=0.5、d=0.20、N0=70；
原243源、88插值格和邻域权重不变，比较6组总量平衡处方。
高施氮区以田内面积加权经验P90为界，全部保留阈值并列；P90针对处方施氮率，
本次分析不沿用NDRE高端参照或风险等级。Spearman用331格平均秩，施氮率差和Jaccard按田内面积。
阈值和秩计算将率舍入至8位小数以识别数值并列，处方实际值与氮量核算不舍入。

最新报告见项目 outputs/reports 目录中的空间稳定性补充版实验报告。
空间分析位于第10—12页，含全部6组指标、源格限幅数量、地图与计算公式。
各情景秩相关0.9835—1.0000；稳定高施氮核心42格、1.0243ha。
k=1、d=0.10的限幅使高率阈值处出现大量并列，故区域重合降低，
不能将这一数值分组现象解释为胁迫面积增加。分析只检验既定参数范围内的稳健性。

