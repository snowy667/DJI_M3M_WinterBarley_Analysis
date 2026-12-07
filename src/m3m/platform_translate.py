"""Presentation translations; scientific codes and stored values stay stable."""
from datetime import date
from functools import lru_cache
import re
from string import Formatter


def public_text(text):
    """清理将展示给用户的文字。先统一旧版演示按钮名称，再移除“第X周”等内部进度前缀。"""
    if text.startswith('恢复') and text.endswith('演示'):
        text='恢复演示参数'
    return re.sub(r'第[一二三四五六七八九十百零0-9]+周\s*[·：:]?\s*','',text)


EN={
 '冬大麦多光谱管理平台':'Winter Barley Multispectral Platform','冬大麦研究田块':'Winter barley study field','多光谱可视化与作物管理':'MULTISPECTRAL ANALYSIS & CROP MANAGEMENT',
 '观测数据':'Observation','功能模块':'Workspace','多光谱影像':'Multispectral imagery','植被指数':'Vegetation indices','长势分布':'Crop growth',
 '区域查询与统计':'Regional queries & statistics','风险与管理建议':'Risk & management guidance','变量施氮':'Variable-rate nitrogen',
 '切换界面语言':'Switch interface language','冬大麦':'Winter barley','春季':'Spring','夏季':'Summer','秋季':'Autumn','冬季':'Winter','约20 m 网格':'Approx. 20 m grid',
 '本期长势与营养相关指标反映田内相对差异；管理建议是基于现有证据的核查计划，施氮量为未作田间响应标定的情景计算。':'Growth and nutrition-related indicators describe relative within-field variation. Guidance supports evidence-based checks; nitrogen rates are scenarios without field response calibration.',
 '计算参数':'Calculation settings','输入来源':'Input source','演示情景':'Demo scenario','自定义输入':'Custom inputs','恢复演示参数':'Reset demo inputs',
 '基准量来源':'Baseline method','按氮预算计算':'Calculate nitrogen budget','直接输入基准率':'Enter baseline rate',
 '演示输入含已施氮60、其他扣减0的假设。':'Demo assumptions: 60 kg N/ha already applied and zero other credits.',
 '管理记录未知时保持空白；填写数值表示本次计算采用该输入。':'Leave unknown records blank. Entered values are used for this calculation.',
 '氮预算与产量记录':'Nitrogen budget & yield record','预算各项单位为kg N/ha；目标产量单位为t/ha。':'Budget inputs: kg N/ha. Target yield: t/ha.',
 '作物氮需求参考值':'Reference crop N requirement','可计入土壤供氮':'Creditable soil N supply','产量调整值':'Yield-related N adjustment',
 '航飞前已施氮量':'Nitrogen applied before imaging','其他供氮扣减':'Other nitrogen credits','目标产量记录 · t/ha':'Target yield record · t/ha',
 '当前50来自区域Nmin参考，已完成深层折算。':'The default 50 is a regional Nmin reference with the deep-soil adjustment already applied.',
 '相对参考产量的氮需求调整，由用户明确给定；可为0。':'Explicit N adjustment relative to the reference yield; zero is valid.',
 '需核对前茬、有机肥等项目是否已计入其他参考值，避免重复扣减。':'Check whether previous-crop and organic-fertilizer credits are already included elsewhere to avoid double counting.',
 '参考产量为7.0 t/ha。目标产量仅随方案记录；计算采用上方明确输入的产量调整值。':'Reference yield: 7.0 t/ha. Target yield is recorded only; the calculation uses the explicit N adjustment above.',
 '请填写调整值':'Enter an adjustment','未知':'Unknown','可选':'Optional','请填写基准率':'Enter a baseline rate','基准率 N₀ · kg N/ha':'Baseline N₀ · kg N/ha',
 '该模式直接采用给定N₀，预算扣减项不再参与本次计算。':'This mode uses the entered N₀ directly; budget deductions are not applied again.',
 '空间分配':'Spatial allocation','NDRE响应系数 k':'NDRE response coefficient k','最大调整幅度 ±d · %':'Maximum adjustment ±d · %',
 '全田预算模式':'Field budget mode','总量平衡':'Equal total N','直接比例':'Direct ratio','均匀施肥':'Uniform application',
 '总量平衡保持全田氮量等于N₀×田内面积；直接比例允许总量变化。':'Equal-total mode preserves N₀ × in-field area; direct-ratio mode allows total N to change.',
 '肥料产品与成本':'Fertilizer product & costs','产品含氮率 · %':'Product nitrogen content · %','产品单价 · EUR/kg':'Product price · EUR/kg',
 '均匀作业费 · EUR/ha':'Uniform application cost · EUR/ha','变量作业费 · EUR/ha':'Variable application cost · EUR/ha','生成处方':'Generate prescription',
 '显示图层':'Map layer','施氮率':'Nitrogen rate','调整比例':'Adjustment','原风险分区':'Original risk zones','赋值来源':'Rate source','赋值方式':'Assignment',
 '地图网格编号按原有顺序从1连续显示，原始数据编号保持不变。':'Map grid labels run consecutively from 1 in the existing grid order. Source data IDs remain unchanged.',
 'NDRE直接计算':'Calculated from NDRE','NDRE计算':'NDRE calculation','邻格插值':'Neighbour interpolation','网格详情':'Grid details','网格编号':'Grid ID',
 '施氮率 · kg N/ha':'Nitrogen rate · kg N/ha','插值来源':'Interpolation sources','源格':'Source grid','权重':'Weight','源率':'Source rate','贡献':'Contribution',
 '红：较高相对风险　黄：中等相对风险　青：常规观察　灰：覆盖不足未分级':'Red: higher relative risk · Amber: moderate risk · Green: routine monitoring · Grey: insufficient coverage',
 '绿：NDRE直接计算243格　橙：邻格插值88格':'Green: 243 NDRE-calculated grids · Amber: 88 interpolated grids',
 '蓝 → 黄 → 红：NDRE由低到高。低覆盖格NDRE仅作描述。':'Blue → yellow → red: increasing NDRE. Values in low-coverage grids are descriptive only.',
 '蓝 → 黄 → 红：由低到高。拖动或滚轮缩放，点击网格查看详情。当前图层无需在线底图。':'Blue → yellow → red: low to high. Pan, zoom and select a grid. No online basemap is required.',
 '方案':'Scenario','组成':'Component','材料费':'Material','作业费':'Application','全田纯氮量 / kg N':'Field nitrogen / kg N',
 '三种方案使用相同N₀、产品和单价；均匀方案使用均匀作业费，其余使用变量作业费。成本未包含产量收入。':'All scenarios use the same N₀, fertilizer and price. Uniform and variable scenarios use their respective application costs. Yield revenue is excluded.',
 '将当前方案固定为对照':'Save current scenario as reference','较固定方案的氮量差 · kg N':'N difference from reference · kg N',
 '较固定方案的成本差 · EUR':'Cost difference from reference · EUR','最大单格率差 · kg N/ha':'Largest grid-rate difference · kg N/ha',
 '固定方案参数：':'Reference parameters: ','先固定一个方案，再改变输入并重新生成，即可查看两次计算的差异。':'Save a reference, change inputs and generate another prescription to compare the results.',
 '下载完整方案 ZIP':'Download scenario ZIP','下载逐格 CSV':'Download grid CSV','下载 GeoJSON':'Download GeoJSON',
 'ZIP包含逐格率、WGS84空间数据、输入和来源记录、求解过程及插值权重。产品率与纯氮率分别输出；通用GIS文件的设备导入尚未验证。':'The ZIP contains grid rates, WGS84 geometry, input provenance, solver trace, interpolation weights and guidance. Product and elemental-N rates are separate; equipment import has not been validated.',
 '分区汇总':'Zone totals','逐格明细':'Grid records','查看范围':'Filter records','全部网格':'All grids','编号':'ID','原风险等级':'Original risk class',
 'NDRE中位数':'Median NDRE','施氮率 kg N/ha':'N rate kg N/ha','产品率 kg/ha':'Product rate kg/ha','田内面积 m²':'In-field area m²',
 '纯氮量 kg N':'Nitrogen kg N','插值源格':'Source grid IDs','核查备注':'Review notes','格数':'Grid count','田内面积 ha':'In-field area ha',
 '纯氮 kg N':'Nitrogen kg N','产品 kg':'Product kg','面积加权率 kg N/ha':'Area-weighted rate kg N/ha','材料费 EUR':'Material EUR','作业费 EUR':'Application EUR','总成本 EUR':'Total cost EUR',
 '数据覆盖与参考资料':'Data coverage & references','当前可用影像仅2024年4月5日春季一期；其他季节需要接入对应影像与参数资料。':'Only the Spring 2024 observation (5 April) is available. Other seasons require their own imagery and parameters.',
 '计算关系':'Calculation methods','m是243个原合格格NDRE中位数。低NDRE采用增加分配的规则；总量平衡通过求c保持全田预算。88格仅使用原合格邻格按有效覆盖面积归一化赋值，氮量按田内实际面积计算。':'m is the median NDRE of the 243 eligible grids. Lower NDRE receives a larger scenario allocation; offset c preserves the field budget in equal-total mode. The 88 remaining grids use eligible neighbours weighted by valid area; N quantities use physical in-field area.',
 '当前为直接比例模式：c=0，允许全田氮量随NDRE分配发生变化。':'Direct-ratio mode: c=0, so NDRE allocation may change the field total.',
 '来源链接与本次参数':'References & current parameters','演示预设采用已施氮60、其他扣减0的假设输入。表单提交后同步更新地图、统计与管理建议导出。':'The demo assumes 60 kg N/ha already applied and zero other credits. Submit the form to update maps, statistics and guidance exports.',
 '请填写左侧参数并点击“生成处方”。自定义输入不会载入未知管理记录的演示值。':'Complete the settings and select Generate prescription. Unknown custom management records are not filled with demo assumptions.',
 '当前数据和计算方法':'Data & calculation methods','当前直接输入N₀=0，故所有网格处方率为0。':'The entered N₀ is zero, so all prescription rates are zero.',
 '全田纯氮量 · kg N':'Field nitrogen · kg N','肥料产品量 · kg':'Fertilizer product · kg','总成本 · EUR':'Total cost · EUR','施氮率范围 · kg N/ha':'N-rate range · kg N/ha',
 '243格计算 · 88格插值':'243 calculated · 88 interpolated','处方地图':'Prescription map','方案对照':'Scenario comparison','明细与导出':'Records & downloads','数据与方法':'Data & methods',
 '运行 scripts/platform/prepare_platform_data.py 整理平台数据后重新载入。':'Prepare the platform dataset, then reload the application.',
 '查看网格':'Select grid','选择影像或图层':'Select image or layer','多光谱波段':'Multispectral bands','4 个':'4 bands','原影像像元':'Original pixel size','约5 cm':'Approx. 5 cm','预览尺寸':'Preview dimensions',
 'Red、Green、NIR、RedEdge均来自多光谱正射；假彩色按标注的通道组合显示。RGB来自已配准的独立RGB正射。':'Red, Green, NIR and RedEdge come from the multispectral orthomosaic. False-colour channels are listed in the layer name. RGB is a separate, co-registered orthomosaic.',
 '统计来自原始分辨率分析成果；中位数由10万箱直方图估计。下方颜色范围仅改变显示，不改变指数和统计。':'Statistics use the full-resolution analysis; median estimates use a 100,000-bin histogram. The colour range changes display only, not index values or statistics.',
 '均值':'Mean','中位数估计':'Estimated median','标准差':'Standard deviation','共同有效像元':'Common valid pixels','颜色显示范围':'Display colour range',
 '全田平均代理分数':'Mean relative growth score','代理分数标准差':'Score standard deviation',
 '长势计算采用EVI2+NDRE等权方案，rank为本田有效像元的百分位秩。连续分数与五级区划均读取既有成果；五级图没有在预览上重新分级。':'The score combines EVI2 and NDRE with equal weights. rank is the within-field percentile rank. Both the continuous score and five classes use existing analysis products; previews do not reclassify them.',
 '影像透明度':'Image opacity','显示20 m网格':'Show 20 m grid','拖动、缩放并点击田内网格查看对应统计。显示图为降采样预览；原始影像与科学结果保留在项目成果目录。':'Pan, zoom and select an in-field grid to inspect statistics. These are downsampled previews of the original imagery and analysis products.',
 '网格统计':'Grid statistics','中位数':' median','此处是原20 m网格统计，不是当前预览像元的读数。':'These are original 20 m grid statistics, not values sampled from a preview pixel.',
 '长势代理中位数':'Median relative growth score','使用原全田分数的分位阈值解释网格中位数。':'The grid median is interpreted using the original field-wide score thresholds.',
 '覆盖不足80%，网格统计仅作描述；风险未分级。':'Coverage is below 80%. Grid statistics are descriptive; risk is unclassified.',
 '显示说明':'Display guide','较低显示值':'Lower values','中间显示值':'Middle values','较高显示值':'Higher values','各通道分别按预览有效值2%—98%拉伸。':'Each channel is stretched between its valid preview 2nd and 98th percentiles.',
 '原分辨率五级面积':'Full-resolution class areas','相对等级':'Relative class','面积 ha':'Area ha','占比 %':'Share %',
 '面积接近各20%由分位分级规则决定，不能解释为相同比例的健康或受胁迫作物。':'Shares close to 20% follow from quantile classification; they do not measure the proportion of healthy or stressed crops.',
 '查看预览值分布':'Preview value distribution','预览样本频数':'Preview sample count','二维预览、下载与源文件':'2D preview, download & source','下载当前显示预览':'Download current preview','源文件：':'Source file: ',
 'Green存在前期白板饱和问题，因此允许查看Green影像，但正式植被指数沿用NDVI、NDRE和EVI2，不纳入GNDVI。':'Green imagery is available for inspection, but calibration-panel saturation limits its quantitative use. The analysis uses NDVI, NDRE and EVI2, excluding GNDVI.',
 '未完成逐格RGB掩膜核查':'Grid-level RGB mask review not completed',
 '本页把影像与长势结果转成田间巡查、对照采样和施肥记录核对计划；逐格施氮调整量按当前处方情景计算。':'This page turns imagery and growth results into field visits, paired sampling and fertilizer-record checks. Grid-level N adjustments follow the current prescription scenario.',
 '优先田间巡查':'Priority field visits','重点区域对照':'Priority-area comparisons','纳入计划网格':'Grids in the plan','田块管理计划':'Field management plan','管理计划':'Management plan','优先补氮候选区':'Priority N top-up candidate',
 '当前选择：':'Selected grid: ',
 '建议行动':'Suggested actions','现场核查行动':'Field actions','施氮情景':'N-rate scenario','核查重点':'Review focus',
 '先核实网格边界和影像有效覆盖；到田间记录作物覆盖与植株状态，补充观察后再解释该格的指数和风险。':'First verify the grid boundary and valid image coverage. Record crop cover and plant condition in the field, then interpret this grid after observations are complete.',
 '同日巡查本格，并与邻近区域对照；记录作物覆盖、植株疏密、叶色和作业痕迹。':'Inspect this grid on the same day as a nearby comparison area. Record crop cover, stand density, leaf colour and operation traces.',
 '先复核多光谱影像清晰度及与RGB的配准，再判断地面植株状态。':'Review multispectral image sharpness and alignment with RGB before assessing plants on the ground.',
 '重点查看田边裸土、稀疏覆盖及混合像元是否影响本格统计。':'Check whether field-edge bare soil, sparse cover or mixed pixels affect this grid’s statistics.',
 '重点复核作业带、可见背景和掩膜边界，并查看剩余冠层。':'Review operation strips, visible background and mask boundaries, and inspect the remaining canopy.',
 '在本格与邻近相对高值参照格的作物区采集配对植株样品测叶片氮。':'Collect paired crop samples from this grid and a nearby relative high-value reference for leaf-N testing.',
 '与邻近常规区域比较；若低值持续，再安排配对采样复核。':'Compare with a nearby routine area; arrange paired sampling if the low values persist.',
 '保留本格作为本期相对冠层参照，并记录同期作物状态。':'Keep this grid as a relative canopy reference for this observation and record crop condition.',
 '后续巡查时记录冠层变化，并与本次观察对照。':'Record canopy changes during follow-up visits and compare them with this observation.',
 '同日巡查本格和邻近相对高值参照格，重点查看田边裸土和稀疏覆盖是否影响作物区；记录作物覆盖、植株疏密、叶色和作业痕迹，并在两处作物区采集配对植株样品测叶片氮。':'On the same day, inspect this grid and a nearby relative high-value reference. Check whether field-edge bare soil and sparse cover affect the crop area; record crop cover, stand density, leaf colour and operation traces, and collect paired crop samples in both areas for leaf-N testing.',
 '同日巡查本格和邻近相对高值参照格，重点查看田边裸土和稀疏覆盖是否影响作物区；记录作物覆盖、植株疏密、叶色和作业痕迹，并在两处作物区采集配对植株样品测叶片氮。':'On the same day, inspect this grid and a nearby relative high-value reference. Check whether field-edge bare soil and sparse cover affect the crop area; record crop cover, stand density, leaf colour and operation traces, and collect paired crop samples in both areas for leaf-N testing.',
 '同日巡查本格和邻近相对高值参照格，记录作物覆盖、植株疏密、叶色和作业痕迹；在两处作物区采集配对植株样品测叶片氮。':'On the same day, inspect this grid and a nearby relative high-value reference. Record crop cover, stand density, leaf colour and operation traces; collect paired crop samples in both areas for leaf-N testing.',
 '尚未生成处方情景；完成处方计算后，这里会显示本格施氮调整量和格内用量。':'No prescription scenario has been generated. This panel will show the grid-level N adjustment and in-grid quantity after the calculation is submitted.',
 '尚未生成处方情景':'Prescription scenario not generated yet',
 '将本格列为优先补氮区域；生成处方后，此处显示施氮率调整量及折算到格内面积的纯氮和肥料产品数量。':'Prioritize this grid for an N top-up. After generating the prescription, this panel shows the rate adjustment and the corresponding elemental-N and fertilizer-product quantities for the in-field area.',
 '本格施氮率与田块基准相同，为{rate} kg N/ha，当前处方不作增减。':'This grid matches the field baseline at {rate} kg N/ha; the current prescription makes no adjustment.',
 '尚无已提交的施氮方案，当前建议依据影像、长势与风险生成；可进入“变量施氮”计算预算后再比较。':'No nitrogen scenario has been submitted. Guidance currently uses imagery, growth and risk. Generate a budget under Variable-rate nitrogen to add a scenario comparison.',
 '原风险分区：红为较高、黄为中等、青为常规、灰为覆盖不足；风险类别沿用既有分区结果。':'Original risk zones: red = higher, amber = moderate, green = routine, grey = insufficient coverage.',
 '依据':'Evidence','建议行动':'Suggested actions','全田建议清单与导出':'Field guidance & downloads','下载管理建议 CSV':'Download guidance CSV','下载管理建议 JSON':'Download guidance JSON','下载管理建议说明':'Download guidance notes',
 '建议规则与解释范围':'Rules & interpretation','规则':'Rule','触发条件':'Trigger','行动':'Action',
 '按原风险等级查询区域，或选择一个及多个网格；面积按田块边界内的实际几何计算。':'Query original risk classes or select one or more grids. Areas use the actual geometry within the field boundary.',
 '查询方式':'Query mode','全田':'Whole field','按风险等级':'By risk class','自选网格':'Select grids','风险等级':'Risk classes','网格编号，可输入编号搜索':'Grid IDs — type to search',
 '仅保留有效覆盖不少于80%的网格':'Only include grids with at least 80% valid coverage','当前没有匹配网格，请调整查询条件。':'No grids match this query. Adjust the filters.',
 '普通网格数据':'General grid data','普通网格表不显示边缘排除和人工掩膜敏感性字段；这些专项字段仅在下方专项表展示。':'The general grid table omits edge-exclusion and manual RGB-mask sensitivity fields. These fields appear only in the separate sensitivity table.',
 '当前筛选中没有其他普通网格。':'No other general grids are included in the current filter.','极端网格专项敏感性结果':'Sensitivity results for selected extreme grids',
 '当前筛选中未包含这7个专项核查网格。':'The current filter does not include any of the seven grids selected for this targeted review.',
 '下载普通网格 CSV':'Download general-grid CSV','下载7格敏感性 CSV':'Download seven-grid sensitivity CSV',
 '选中区域':'Selected region','田内面积':'In-field area','原合格网格':'Eligible grids','区域统计':'Regional statistics','统计项':'Statistic','结果':'Value',
 'NDVI网格中位数加权均值':'Area-weighted mean of grid NDVI medians','NDRE网格中位数加权均值':'Area-weighted mean of grid NDRE medians',
 'EVI2网格中位数加权均值':'Area-weighted mean of grid EVI2 medians','长势分数网格均值的加权均值':'Area-weighted mean growth score',
 '覆盖不足格的指数与长势统计仅作描述；可勾选覆盖筛选后再比较。':'Index and growth values in low-coverage grids are descriptive. Apply the coverage filter to exclude them.',
 '下载查询记录 CSV':'Download query CSV','下载查询区域 GeoJSON':'Download region GeoJSON','下载区域统计 JSON':'Download statistics JSON',
 '按实际田内面积加权的已有网格统计汇总，不是查询区原分辨率像元的重新统计。':'Summary of existing grid statistics weighted by actual in-field area, rather than a new full-resolution pixel analysis.',
 '较高相对风险区':'Higher relative risk','中等相对风险区':'Moderate relative risk','常规观察区':'Routine monitoring','覆盖不足未分级':'Insufficient coverage — unclassified',
 '相对低':'Relatively low','相对偏低':'Below average','中间':'Middle','相对偏高':'Above average','相对高':'Relatively high',
 'Red 红光':'Red','Green 绿光':'Green','NIR 近红外':'NIR','RedEdge 红边':'Red edge','假彩色 NIR / Red / Green':'False colour · NIR / Red / Green','红边组合 NIR / RedEdge / Red':'Red-edge composite · NIR / RedEdge / Red',
 'RGB 配准正射':'Co-registered RGB orthomosaic','EVI2 + NDRE 相对长势分数':'EVI2 + NDRE relative growth score','EVI2 + NDRE 长势五级分区':'EVI2 + NDRE five growth classes',
 'RGB Red到多光谱Red的全局相似变换':'Global RGB Red to multispectral Red similarity registration',
 '显示预览经降采样并投影；统计沿用原全分辨率成果。单波段及组合按预览有效像元2—98百分位拉伸。':'Previews are downsampled and reprojected; statistics retain their full-resolution sources. Spectral channels use a 2nd–98th percentile display stretch.',
 '概略土壤图中99.9157%为砂土组1、0.0843%为弱壤质砂土组2，均为轻质土。':'The generalized soil map assigns 99.9157% to sand group 1 and 0.0843% to slightly loamy sand group 2; both are light soils.',
 'LELF 2024 冬大麦前茬玉米：总量59、可计入50 kg N/ha。50已计入深层折算。':'LELF 2024 reference for winter barley after maize: total Nmin 59, creditable Nmin 50 kg N/ha. The value 50 already includes the deep-soil adjustment.',
 '2023年青贮玉米申报记录与田块重叠98.68895%，尚无农场记录验证。':'Declared silage maize in 2023 overlaps 98.68895% of the field; farm records have not verified the rotation.',
 '已核查相对高端参照；未验证足氮':'Reviewed relative high reference; nitrogen sufficiency is unverified',
 '田边及可见背景影响明显；需核查冠层和混合像元':'Field-edge and visible-background sensitivity; check canopy and mixed pixels',
 '作业带有贡献；端部判断对描边敏感':'Operation strips contribute; edge interpretation is sensitive to mask outlines',
 '背景排除后低端持续；原多光谱局部模糊待复核':'Low-end status persists after background exclusion; local multispectral blur requires review',
 '覆盖不足80%；不参与风险等级推断':'Coverage below 80%; excluded from risk classification',
 '先复核影像质量':'Review image quality first','田边与背景优先核查':'Prioritize field-edge and background checks','作业带与定位敏感性核查':'Check operation strips and alignment sensitivity',
 '重点冠层与营养状况核查':'Priority canopy and nutrition checks','相对偏低区域巡查':'Inspect relatively low-value areas','补充覆盖与现场观察':'Add coverage and field observations',
 '较低长势区域巡查':'Inspect lower-growth areas','相对参照区域观察':'Monitor relative reference areas','常规观察':'Routine monitoring',
 '有效覆盖不足80%':'Valid coverage below 80%','核查田界与覆盖；当前率来自邻格插值，先补充观察再解释区域状态。':'Check field boundaries and coverage. The current rate is interpolated from neighbours; add observations before interpreting local status.',
 '核查记录提示局部影像模糊':'Review records flag local image blur','先检查原多光谱与RGB配准、清晰度；影像复核后再判断地面植株。':'Review multispectral/RGB alignment and sharpness before assessing plants on the ground.',
 '原低端格在5 m田边排除后退出P0—10，且保留面积不少于50%':'An original low-end grid leaves P0–10 after a 5 m edge exclusion while retaining at least 50% of its area',
 '优先核查田边裸土、稀疏覆盖和混合像元；分别记录冠层区与背景区。':'Prioritize edge soil, sparse cover and mixed-pixel checks. Record canopy and background areas separately.',
 '人工掩膜变动后百分位跨过P10':'Percentile crosses P10 under alternative manual masks','复核作业带、可见背景和掩膜边界，并检查剩余冠层，保留定位敏感性记录。':'Review operation strips, visible background and mask outlines; inspect the remaining canopy and retain alignment-sensitivity records.',
 '四种掩膜设置均保留低端':'Low-end status persists under all four mask settings','在影像质量通过复核后，优先巡查剩余冠层；安排匹配的植株/土样或管理记录核对。':'After image quality is checked, prioritize the remaining canopy and obtain matched plant/soil samples or management records.',
 'NDRE原始等级为较高相对风险':'Original NDRE class is higher relative risk','记录现场覆盖、叶色与植株状态，安排同日对照采样，区分营养及其他影响。':'Record canopy cover, leaf colour and plant condition. Arrange same-day reference sampling to examine nutritional and other influences.',
 'NDRE等级为中等相对风险':'Original NDRE class is moderate relative risk','安排巡查并与相邻常规区域比较，关注持续低值与冠层覆盖差异。':'Inspect and compare with nearby routine areas, focusing on persistent low values and canopy-cover differences.',
 '标注的相对高端参照格':'A designated relative high-reference grid','保留为本期冠层外观的相对参照，持续记录；该标记不等于足氮验证。':'Keep as a relative canopy reference for this observation and continue recording; the label does not establish nitrogen sufficiency.',
 '网格长势代理中位数处于本田较低两级':'Grid median growth score falls in the two lower relative classes','查看RGB中的覆盖、裸土和作业痕迹，记录长势差异；结合NDRE风险判断核查重点。':'Inspect RGB for cover, exposed soil and operation traces. Record growth differences and combine them with NDRE risk to prioritize checks.',
 '没有触发上述重点规则':'No priority rule is triggered','按常规巡查记录冠层变化；获得新日期影像后比较变化趋势。':'Record canopy changes during routine checks and compare trends when another observation becomes available.',
 '优先巡查优先级1—2的网格，并与邻近相对高值区域同期比较；记录作物覆盖、植株疏密、叶色和作业痕迹。':'Visit priority 1–2 grids and compare them with nearby relative high-value areas on the same day. Record crop cover, stand density, leaf colour and operation traces.',
 '在重点低值区和相对高值参照区的作物行采集配对植株样品测叶片氮，记录网格编号、位置和日期。':'Collect paired crop samples from low-value priority areas and relative high-value references for leaf-N testing; record grid ID, location and date.',
 '核对当季施氮、前茬及其他供氮记录，更新田块施氮预算后再安排变量施肥。':'Check current-season N applications, previous crop and other N-supply records. Update the field N budget before planning variable-rate application.',
 '到田边检查作物覆盖和植株疏密，并与田内相邻区域比较；记录裸土、稀疏植株和作业痕迹。':'Inspect crop cover and stand density at the field edge, compare with the adjacent interior, and record bare soil, sparse plants and operation traces.',
 '同日巡查本格和邻近相对高值区，比较作物覆盖、植株疏密、叶色和作业痕迹；在两处作物区采集配对样品测叶片氮。':'On the same day, inspect this grid and a nearby relative high-value area. Compare crop cover, stand density, leaf colour and operation traces; collect paired crop samples in both areas for leaf-N testing.',
 '巡查剩余作物行并与邻近相对高值区同期比较；记录植株状态，并采集配对植株样品测叶片氮。':'Inspect the remaining crop rows and compare them with a nearby relative high-value area on the same day. Record plant condition and collect paired crop samples for leaf-N testing.',
 '增施':'increase','减施':'decrease',
 '当前输入扣减后N₀为0，所有处方率为0；核对预算各项与单位，保留真实记录，不为获得非零地图而改数。':'The entered deductions leave N₀=0, so every prescription rate is zero. Check values and units against records; do not alter records just to obtain a nonzero map.',
 '本期相对长势和氮营养相关风险的核查与管理计划':'Review and management plan for relative growth and nitrogen-related risk',
 '建议由公开列出的规则和现有证据生成；无独立氮素标定，不确诊缺氮或氮过量；不生成缺少依据的灌溉、施药或实测施肥量。':'Guidance is generated from published rules and available evidence. It does not diagnose N deficiency or excess without independent calibration, or prescribe unsupported irrigation, pesticide or validated fertilizer rates.',
 '作物管理核查建议':'Crop management review guidance','网格':'Grid','优先级':'Priority','建议':'Guidance','原风险':'Original risk','长势分数':'Growth score','长势等级':'Growth class','行动':'Action',
 '数据路径必须位于项目目录内':'Data paths must remain within the project directory','数据目录为空或存在重复数据编号':'The data catalogue is empty or contains duplicate IDs',
 '存在空或无效的网格几何':'Grid geometry is empty or invalid','坐标系缺失或网格编号重复':'Missing CRS or duplicate grid IDs','记录面积与网格田内几何面积不一致':'Recorded area does not match in-field geometry',
 '无效的输入来源或基准量模式':'Invalid input source or baseline mode','缺少氮预算输入':'Missing nitrogen-budget inputs','基准量与氮预算输入不一致':'Baseline rate does not match the entered budget',
 '作物氮需求':'Crop N requirement','产量调整':'Yield-related N adjustment','可计入供氮':'Creditable N supply','目标产量必须为正数':'Target yield must be positive',
 '示例假设与区域参考':'Demo assumptions and regional references','用户输入，未经平台独立验证':'User inputs, not independently verified',
 'NDRE相对差异驱动的施氮情景；未进行实测氮素或施肥响应标定。':'Nitrogen-allocation scenario driven by relative NDRE variation, without measured-N or fertilizer-response calibration.',
 '通用GIS交换文件；未验证大疆设备导入。':'Generic GIS exchange files; DJI equipment import has not been validated.',
 '查询区域为空':'The query region is empty','影像与当前数据记录不匹配':'Imagery does not match the selected observation','预览图层网格不一致':'Preview layer grids do not match','显示范围上限必须大于下限':'Display maximum must exceed the minimum',
 '请填写基准率N₀；未知值不会自动作为0。':'Please enter baseline N₀. Unknown values are not treated as zero.',
}
EN={public_text(k):v for k,v in EN.items()}

TEMPLATES={
 '专项敏感性分析只针对预先选定的7个极端网格（4个相对高端参照格和3个低端候选格）；其余网格未做该项检查。本次查询显示：{grid_ids}。':'Targeted sensitivity analysis covers seven preselected extreme grids: four relative high references and three low-end candidates. Other grids were not assessed. This query shows: {grid_ids}.',
 '建议将本格施氮率由{baseline}调整至{rate} kg N/ha，{direction}{delta} kg N/ha。按格内面积{area} m²折算，{direction}纯氮{n_amount} kg；按{fraction}%含氮率折算，约需肥料产品{product_amount} kg。':'Recommended rate for this grid: {baseline} to {rate} kg N/ha ({direction} {delta} kg N/ha). For {area} m² of in-field area, this changes elemental N by {n_amount} kg; at {fraction}% N content, the fertilizer-product change is about {product_amount} kg.',
 'RGB掩膜核查对象为网页显示编号{ids}。这些是NDRE相对排名双侧极端网格；对RGB中可见的疑似非冠层区域进行人工标注，排除标注像元后重算NDRE，用于检验候选格对影像组成是否敏感；此项核查不判定痕迹成因。':'RGB mask review covers display grid IDs {ids}. These are extreme grids at both tails of the relative NDRE ranking. Suspected non-canopy areas visible in RGB are manually annotated and excluded before recalculating NDRE to assess sensitivity to image composition; this check does not determine the cause of the traces.',
 '色标范围：{low} — {high} {unit}':'Colour range: {low} — {high} {unit}',
 '田内面积：{area} m²  \n纯氮量：{amount} kg N  \n肥料产品率：{product} kg/ha  \nNDRE中位数：{ndre}  \n影像覆盖率：{coverage}':'In-field area: {area} m²  \nNitrogen: {amount} kg N  \nProduct rate: {product} kg/ha  \nMedian NDRE: {ndre}  \nImage coverage: {coverage}',
 '田内面积：{area} m²  \n影像有效覆盖：{coverage}':'In-field area: {area} m²  \nValid image coverage: {coverage}',
 '第{ring}圈；全部源来自原合格格。':'Neighbour ring {ring}; all sources are eligible grids.',
 '田内面积 **{area} ha**；原合格源 **{eligible}格**；邻格赋值 **{filled}格**。':'In-field area **{area} ha** · **{eligible} eligible grids** · **{filled} interpolated grids**.',
 '预算平衡：{iterations}次迭代；总量差 {difference} kg N；容差 {tolerance} kg N。':'Budget balance: {iterations} iterations; total difference {difference} kg N; tolerance {tolerance} kg N.',
 '当前预算 N₀=max(0, {expression})=0，故所有网格处方率为0。请核对输入与单位。':'N₀=max(0, {expression})=0. All grid rates are zero; check input values and units.',
 '{value} 较均匀':'{value} vs uniform','含氮 {fraction}':'{fraction} nitrogen content',
 '当前结果：{label} / {mode} · N₀={n0} kg N/ha · k={k} · 上限±{cap}。修改表单后点击“生成处方”更新。':'Current: {label} / {mode} · N₀={n0} kg N/ha · k={k} · cap ±{cap}. Submit Generate prescription after editing inputs.',
 '**{risk}** · {method}':'**{risk}** · {method}',
 '网格 {region_id}\n施氮率 {tooltip_rate} kg N/ha\n产品率 {tooltip_product} kg/ha\nNDRE {tooltip_ndre}\n{tooltip_source}':'Grid {region_id}\nNitrogen rate {tooltip_rate} kg N/ha\nProduct rate {tooltip_product} kg/ha\nNDRE {tooltip_ndre}\n{tooltip_source}',
 '网格 {region_id}\nNDRE中位数 {ndre_text}\n长势分数中位数 {growth_text}\n{risk_label}':'Grid {region_id}\nMedian NDRE {ndre_text}\nMedian growth score {growth_text}\n{risk_label}',
 '网格中位数对应：**{level}**':'Grid median class: **{level}**','原风险：**{risk}**':'Original risk: **{risk}**',
 '显示范围：{low}—{high}':'Display range: {low}—{high}',
 '2%—98%拉伸：{low}—{high}，属于近似反射率的显示强度。':'2nd–98th percentile stretch: {low}—{high}, for approximate reflectance display.',
 '原始网格：{width} × {height}；{crs}。':'Original grid: {width} × {height}; {crs}.',
 '**{title}** · {date} · {crop} · {stage}':'**{title}** · {date} · {crop} · {stage}',
 '**网格{grid} · 优先级{priority}**':'**Grid {grid} · Priority {priority}**',
 '当前已提交情景率：{rate} kg N/ha。':'Submitted scenario rate: {rate} kg N/ha.',
 '{count} 格':'{count} grids','{index}中位数':'Median {index}',
 '数据无法载入：{error}':'Unable to load data: {error}','影像预览无法载入：{error}':'Unable to load imagery: {error}',
 '长势资料无法载入：{error}':'Unable to load growth data: {error}',
 '请填写：{fields}。未知值不会自动作为0。':'Please enter: {fields}. Unknown values are not treated as zero.',
 '有效覆盖率{coverage}；原风险未分级。':'Valid coverage {coverage}; original risk is unclassified.',
 '原NDRE P{original}；排除田边5 m后P{edge}，保留{area}面积。':'Original NDRE P{original}; P{edge} after 5 m edge exclusion, with {area} area retained.',
 '四种掩膜结果P{low}—P{high}；{retained}/{total}次保留低端。':'Four masks give P{low}—P{high}; {retained}/{total} retain low-end status.',
 '{retained}/{total}次掩膜试验保留低端。':'Low-end status persists in {retained}/{total} mask tests.',
 '原风险等级：{risk}；NDRE P{rank}。':'Original risk: {risk}; NDRE P{rank}.',
 '长势代理中位数{score}/100，对应本田第{level}级。':'Median relative growth score {score}/100; within-field class {level}.',
 'NDRE中位数{ndre}；原风险为{risk}。':'Median NDRE {ndre}; original risk: {risk}.',
 '当前已提交情景N₀={n0} kg N/ha，全田纯氮{amount} kg N；结合核查结果评估该情景的适用性。':'Submitted scenario: N₀={n0} kg N/ha, total N {amount} kg N. Assess its suitability alongside field checks.',
 '观测日期：{date}；数据：{dataset}':'Observation date: {date}; dataset: {dataset}',
 '## 网格{grid} 优先级{priority} {title}':'## Grid {grid} · Priority {priority} · {title}',
 '当前情景率：{rate} kg N/ha':'Scenario rate: {rate} kg N/ha',
}

@lru_cache(maxsize=1)
def compiled_templates():
    """把带占位符的中英文模板编译成可匹配规则，并缓存结果以便重复使用。

    用 Formatter 拆分普通文字和 {变量}；普通文字按正则转义，变量生成命名捕获组，
    同名变量再次出现时使用反向引用，确保模板中的重复字段内容一致。
    """
    result=[]
    for source,target in TEMPLATES.items():
        seen=set();parts=[]
        # Formatter 将模板拆成固定文本片段和 {字段} 占位符。
        for literal,field,_,_ in Formatter().parse(source):
            parts.append(re.escape(literal))
            if field:
                # 字段首次出现时捕获；再次出现时要求与首次捕获内容相同。
                parts.append(f'(?P={field})' if field in seen else f'(?P<{field}>.+?)');seen.add(field)
        result.append((re.compile(''.join(parts),re.DOTALL),target))
    return result


def translate(text,language='en'):
    """把单条界面文案转换为指定语言。

    先清理内部周次标签，再依次尝试精确词典、占位符模板、标题/列表/多行格式，
    最后用词典做局部替换；非字符串和无需翻译的文字原样返回。
    """
    if not isinstance(text,str):return text
    text=public_text(text)
    if language=='zh' or not re.search(r'[\u3400-\u9fff]',text):return text
    if text in EN:return EN[text]
    for pattern,target in compiled_templates():
        match=pattern.fullmatch(text)
        if match:return target.format(**{k:translate(v,language) for k,v in match.groupdict().items()})
    if text.startswith('#'):
        match=re.match(r'^(#+\s+)(.*)$',text,re.DOTALL)
        if match:return match[1]+translate(match[2],language)
    if text.startswith('**') and text.endswith('**'):return '**'+translate(text[2:-2],language)+'**'
    if text.startswith(('• ','- ')):return text[:2]+translate(text[2:],language)
    if '\n' in text:return '\n'.join(translate(x,language) for x in text.split('\n'))
    for source in sorted(EN,key=len,reverse=True):
        if source in text:text=text.replace(source,EN[source])
    return text


def translate_data(value,language='en'):
    """递归翻译嵌套数据中的字符串，保留字典键及数字、布尔值等非文字数据。"""
    if isinstance(value,str):return translate(value,language)
    if isinstance(value,list):return [translate_data(x,language) for x in value]
    if isinstance(value,dict):return {key:translate_data(x,language) for key,x in value.items()}
    return value


FIELDS={
 'region_id':('网格编号','Grid ID'),'grid_row':('网格行','Grid row'),'grid_col':('网格列','Grid column'),
 'grid_id':('网格编号','Grid ID'),'source_id':('源网格编号','Source grid ID'),'target_id':('目标网格编号','Target grid ID'),
 'eligible':('覆盖合格','Eligible coverage'),'valid_area_m2':('有效像元面积 m²','Valid-pixel area m²'),
 'field_area_m2':('田内面积 m²','In-field area m²'),'ndvi_median':('NDVI中位数','Median NDVI'),
 'ndre_median':('NDRE中位数','Median NDRE'),'evi2_median':('EVI2中位数','Median EVI2'),
 'coverage_fraction':('有效覆盖率','Valid coverage'),'ndre_percentile_rank':('NDRE百分位','NDRE percentile'),
 'risk_code':('原风险代码','Original risk code'),'risk_class':('原风险等级','Original risk class'),
 'review_note':('核查备注','Review note'),'is_relative_high_reference':('相对高端参照','Relative high reference'),
 'proxy_mean':('长势分数均值','Mean growth score'),'proxy_median_approx':('长势分数中位数估计','Estimated median growth score'),
 'proxy_std_population':('长势分数标准差','Growth score SD'),'edge5_percentile':('排边5 m后百分位','Percentile after 5 m edge exclusion'),
 'edge5_retained_fraction':('排边5 m面积保留率','Area retained after 5 m edge exclusion'),
 'mask_base_percentile':('基础掩膜后百分位','Percentile after base mask'),'mask_min_percentile':('掩膜试验最低百分位','Lowest mask-test percentile'),
 'mask_max_percentile':('掩膜试验最高百分位','Highest mask-test percentile'),'mask_tail_retained_settings':('掩膜试验保留低端次数','Mask tests retaining low-end status'),
 'mask_settings':('掩膜试验次数','Mask-test count'),
}


def localize_frame(frame,language='en',columns=True):
    """复制并本地化表格：翻译字符串单元格，并按 FIELDS 映射列名；不修改原表。"""
    if not hasattr(frame,'columns'):return frame
    result=frame.copy()
    for key in result.columns:result[key]=result[key].map(lambda x:translate(x,language) if isinstance(x,str) else x)
    if columns:
        result=result.rename(columns={key:FIELDS[key][0 if language=='zh' else 1] if key in FIELDS else translate(key,language) for key in result.columns})
    return result


def season_label(metadata,language='en'):
    """从观测日期和季节生成标签；中文格式为“年份+季节”，英文格式为“季节+年份”。"""
    year=date.fromisoformat(metadata['date']).year
    return f'{year}年{metadata["season"]}' if language=='zh' else f'{translate(metadata["season"],"en")} {year}'
