"""Evidence-linked management review rules, without an external language model."""
from datetime import datetime,timezone
import numpy as np
import pandas as pd

RULES={
    'COVERAGE':('有效覆盖不足80%','核查田界与覆盖；当前率来自邻格插值，先补充观察再解释区域状态。'),
    'IMAGE_QUALITY':('核查记录提示局部影像模糊','先检查原多光谱与RGB配准、清晰度；影像复核后再判断地面植株。'),
    'EDGE_BACKGROUND':('原低端格在5 m田边排除后退出P0—10，且保留面积不少于50%','到田边检查作物覆盖和植株疏密，并与田内相邻区域比较；记录裸土、稀疏植株和作业痕迹。'),
    'MASK_SENSITIVE':('人工掩膜变动后百分位跨过P10','同日巡查本格和邻近相对高值区，比较作物覆盖、植株疏密、叶色和作业痕迹；在两处作物区采集配对样品测叶片氮。'),
    'PERSISTENT_LOW':('四种掩膜设置均保留低端','巡查剩余作物行并与邻近相对高值区同期比较；记录植株状态，并采集配对植株样品测叶片氮。'),
    'HIGH_RISK':('NDRE原始等级为较高相对风险','记录现场覆盖、叶色与植株状态，安排同日对照采样，区分营养及其他影响。'),
    'MEDIUM_RISK':('NDRE等级为中等相对风险','安排巡查并与相邻常规区域比较，关注持续低值与冠层覆盖差异。'),
    'RELATIVE_REFERENCE':('标注的相对高端参照格','保留为本期冠层外观的相对参照，持续记录；该标记不等于足氮验证。'),
    'LOW_GROWTH':('网格长势代理中位数处于本田较低两级','查看RGB中的覆盖、裸土和作业痕迹，记录长势差异；结合NDRE风险判断核查重点。'),
    'ROUTINE':('没有触发上述重点规则','按常规巡查记录冠层变化；获得新日期影像后比较变化趋势。')
}


def _management_plan(rules,eligible,risk_code,is_relative_reference,growth_class):
    """Build a practical per-grid field plan from that grid's evidence flags."""
    if not eligible:
        return ('先核实网格边界和影像有效覆盖；到田间记录作物覆盖与植株状态，'
                '补充观察后再解释该格的指数和风险。')
    parts=['同日巡查本格，并与邻近区域对照；记录作物覆盖、植株疏密、叶色和作业痕迹。']
    if 'IMAGE_QUALITY' in rules:
        parts.append('先复核多光谱影像清晰度及与RGB的配准，再判断地面植株状态。')
    if 'EDGE_BACKGROUND' in rules:
        parts.append('重点查看田边裸土、稀疏覆盖及混合像元是否影响本格统计。')
    if 'MASK_SENSITIVE' in rules:
        parts.append('重点复核作业带、可见背景和掩膜边界，并查看剩余冠层。')
    if 'PERSISTENT_LOW' in rules or risk_code==3 or (growth_class is not None and growth_class<=2):
        parts.append('在本格与邻近相对高值参照格的作物区采集配对植株样品测叶片氮。')
    elif risk_code==2:
        parts.append('与邻近常规区域比较；若低值持续，再安排配对采样复核。')
    elif is_relative_reference:
        parts.append('保留本格作为本期相对冠层参照，并记录同期作物状态。')
    else:
        parts.append('后续巡查时记录冠层变化，并与本次观察对照。')
    return ' '.join(dict.fromkeys(parts))


def _scenario_action(rate,baseline,area,fraction):
    """比较单格情景率和田块基准率，按实际网格面积换算纯氮增减量，再按产品含氮率换算肥料产品量。"""
    if rate is None:return None
    delta=rate-baseline
    if abs(delta)<1e-9:
        return f'本格施氮率与田块基准相同，为{rate:.2f} kg N/ha，当前处方不作增减。'
    direction='增施' if delta>0 else '减施'
    nitrogen=delta*area/10000
    product=nitrogen/fraction if fraction>0 else 0.0
    return (f'建议将本格施氮率由{baseline:.2f}调整至{rate:.2f} kg N/ha，'
            f'{direction}{abs(delta):.2f} kg N/ha。按格内面积{area:.2f} m²折算，'
            f'{direction}纯氮{abs(nitrogen):.2f} kg；按{fraction:.0%}含氮率折算，约需肥料产品{abs(product):.2f} kg。')


def generate_management_report(grid,metadata,layers,result=None):
    """逐格检查覆盖、NDRE、掩膜、边缘和长势证据，触发公开规则并生成优先级、依据、管理计划及情景施氮建议。"""
    thresholds=np.asarray(layers['growth_grid_thresholds'],dtype=float)
    items=[]
    for row in grid.itertuples():
        evidence=[];rules=[]
        def add(rule,detail):
            """仅首次记录某规则，避免重复规则及其证据重复出现在报告中。"""
            if rule not in rules:rules.append(rule);evidence.append(detail)
        if not row.eligible:add('COVERAGE',f'有效覆盖率{row.coverage_fraction:.1%}；原风险未分级。')
        else:
            note=str(row.review_note or '')
            if '模糊' in note:add('IMAGE_QUALITY',note)
            if (pd.notna(row.edge5_percentile) and row.ndre_percentile_rank<=10
                    and row.edge5_percentile>10 and row.edge5_retained_fraction>=.5):
                add('EDGE_BACKGROUND',f'原NDRE P{row.ndre_percentile_rank:.2f}；排除田边5 m后P{row.edge5_percentile:.2f}，保留{row.edge5_retained_fraction:.1%}面积。')
            if pd.notna(row.mask_min_percentile) and row.mask_min_percentile<=10<row.mask_max_percentile:
                add('MASK_SENSITIVE',f'四种掩膜结果P{row.mask_min_percentile:.2f}—P{row.mask_max_percentile:.2f}；{int(row.mask_tail_retained_settings)}/{int(row.mask_settings)}次保留低端。')
            if pd.notna(row.mask_settings) and row.mask_settings>0 and row.mask_tail_retained_settings==row.mask_settings and row.risk_code==3:
                add('PERSISTENT_LOW',f'{int(row.mask_tail_retained_settings)}/{int(row.mask_settings)}次掩膜试验保留低端。')
            if row.risk_code==3:add('HIGH_RISK',f'原风险等级：{row.risk_class}；NDRE P{row.ndre_percentile_rank:.2f}。')
            elif row.risk_code==2:add('MEDIUM_RISK',f'原风险等级：{row.risk_class}；NDRE P{row.ndre_percentile_rank:.2f}。')
            if row.is_relative_high_reference:add('RELATIVE_REFERENCE',str(row.review_note))
        value=float(row.proxy_median_approx)
        growth_class=int(np.searchsorted(thresholds,value,side='left')+1) if np.isfinite(value) else None
        if row.eligible and growth_class is not None and growth_class<=2:
            add('LOW_GROWTH',f'长势代理中位数{value:.2f}/100，对应本田第{growth_class}级。')
        if not rules:add('ROUTINE',f'NDRE中位数{row.ndre_median:.4f}；原风险为{row.risk_class}。')
        if 'IMAGE_QUALITY' in rules:priority,title=1,'先复核影像质量'
        elif 'EDGE_BACKGROUND' in rules:priority,title=1,'田边与背景优先核查'
        elif 'MASK_SENSITIVE' in rules:priority,title=1,'作业带与定位敏感性核查'
        elif row.risk_code==3:priority,title=2,'重点冠层与营养状况核查'
        elif row.risk_code==2:priority,title=2,'相对偏低区域巡查'
        elif not row.eligible:priority,title=3,'补充覆盖与现场观察'
        elif 'LOW_GROWTH' in rules:priority,title=3,'较低长势区域巡查'
        elif 'RELATIVE_REFERENCE' in rules:priority,title=4,'相对参照区域观察'
        else:priority,title=4,'常规观察'
        rate=None
        if result is not None:
            current=result['grid'].loc[result['grid'].region_id==row.region_id].iloc[0]
            rate=float(current.rate_kg_n_ha)
        area=float(row.field_area_m2)
        baseline=float(result['summary']['n0_kg_n_ha']) if result is not None else None
        fraction=float(result['summary']['product_n_fraction']) if result is not None else None
        plan=_management_plan(rules,bool(row.eligible),int(row.risk_code),bool(row.is_relative_high_reference),growth_class)
        items.append(dict(grid_id=int(row.region_id),priority=priority,title=title,
                          risk_class=str(row.risk_class),eligible=bool(row.eligible),
                          area_m2=area,ndre_median=float(row.ndre_median),
                          growth_score_median=value,growth_class=growth_class,
                          rule_ids=rules,evidence=evidence,management_plan=plan,
                          actions=[RULES[r][1] for r in rules],scenario_rate_kg_n_ha=rate,
                          scenario_action=_scenario_action(rate,baseline,area,fraction) if rate is not None else None))
    items.sort(key=lambda x:(x['priority'],x['grid_id']))
    global_actions=[
        '优先巡查优先级1—2的网格，并与邻近相对高值区域同期比较；记录作物覆盖、植株疏密、叶色和作业痕迹。',
        '在重点低值区和相对高值参照区的作物行采集配对植株样品测叶片氮，记录网格编号、位置和日期。',
        '核对当季施氮、前茬及其他供氮记录，更新田块施氮预算后再安排变量施肥。'
    ]
    if result is not None:
        s=result['summary']
        if s['n0_kg_n_ha']==0:
            global_actions.insert(0,'当前输入扣减后N₀为0，所有处方率为0；核对预算各项与单位，保留真实记录，不为获得非零地图而改数。')
    return dict(schema_version=1,rule_version='evidence-rules-1',created_utc=datetime.now(timezone.utc).isoformat(),
                dataset_id=metadata['id'],observation_date=metadata['date'],
                scope='本期相对长势和氮营养相关风险的核查与管理计划',
                interpretation='建议由公开列出的规则和现有证据生成；无独立氮素标定，不确诊缺氮或氮过量；不生成缺少依据的灌溉、施药或实测施肥量。',
                prescription_parameters=result['manifest']['parameters'] if result is not None else None,
                grid_count=len(items),priority_counts={str(k):sum(x['priority']==k for x in items) for k in range(1,5)},
                global_actions=global_actions,items=items)


def management_table(report):
    """把结构化管理报告中的逐格字段整理为适合网页展示和 CSV 导出的表格。"""
    return pd.DataFrame([dict(网格=x['grid_id'],优先级=x['priority'],核查重点=x['title'],原风险=x['risk_class'],
                              长势分数=x['growth_score_median'],长势等级=x['growth_class'],
                              管理计划=x['management_plan'],依据='；'.join(x['evidence']),
                              建议=x['scenario_action'] or '尚未生成处方情景')
                         for x in report['items']])


def management_markdown(report):
    """将全田行动和逐格计划、依据、建议排成 Markdown 文本，供用户下载查看。"""
    text=['# 作物管理核查建议',f"观测日期：{report['observation_date']}；数据：{report['dataset_id']}",
          report['interpretation'],'## 田块管理计划']
    text.extend('- '+x for x in report['global_actions'])
    for x in report['items']:
        text.extend([f"## 网格{x['grid_id']} 优先级{x['priority']} {x['title']}",
                     '管理计划：'+x['management_plan'],
                     '依据：'+'；'.join(x['evidence']),
                     '建议：'+(x['scenario_action'] or '尚未生成处方情景')])
    return '\n\n'.join(text)
