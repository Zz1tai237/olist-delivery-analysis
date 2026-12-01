# Olist 电商履约与客户体验分析

使用 SQL、Python（Pandas）和 Power BI 分析巴西电商订单。项目关注三个问题：履约何时、何地出现异常，超时与低评是否同时出现，以及哪些订单群体值得优先排查。

## Power BI 履约看板

![Power BI 订单履约概览。上方为四张对齐的 KPI 卡片，月度折线标出 2018 年 3 月的 18.96% 峰值。](results/power-bi-dashboard.png)

截图为客户州选中「所有」时的总览。趋势图按下单月份展示 2017 年 2 月至 2018 年 7 月。 [查看 PDF 项目报告](results/olist-project-report.pdf)

## 主要结果

| 指标 | 结果 | 样本说明 |
| --- | ---: | --- |
| 总订单数 | 99,441 | 一笔订单一行，保留全部订单状态 |
| 已送达订单超时率 | 6.77%（6,534 / 96,470） | 已送达且通过日期校验的订单 |
| 平均送达时长 | 12.56 天 | 从下单到实际送达，使用完整时间戳 |
| 整体低评率 | 14.69%（14,494 / 98,673） | 评分 1～2 为低评，分母为有有效评分的订单 |

1. **2018 年 3 月出现超时高峰。** 在 2017 年 2 月至 2018 年 7 月的主分析区间，2018 年 3 月超时率为 **18.96%（1,328 / 7,003）**。同年 2 月为 14.13%，4 月回落到 4.50%。
2. **州内超时率上升解释了 2 月到 3 月的大部分算术变化。** 整体上升 4.84 个百分点。州内超时率变化贡献 +5.27 个百分点，订单地区结构变化贡献 −0.43 个百分点。MG 和 SP 的贡献居前，可优先排查。MG 的超时率从 8.35%（66 / 790）升到 20.44%（175 / 856）。
3. **超时订单的低评率更高，差距对样本筛选敏感。** 在有效履约且有评分的订单中，超时组和未超时组的低评率分别为 62.42% 和 9.27%，相差 53.15 个百分点。仅保留记录中评价回答时间晚于送达时间的订单后，两组差距为 10.19 个百分点，超时组只保留约 30% 的原有评分样本。该比较描述观察到的关联，因果效应无法由此识别。

[月度超时率](results/monthly_late_rate.png) · [月度订单量](results/monthly_order_volume.png) · [核心指标](results/metrics_summary.csv) · [州级变化拆解](results/state_change_decomposition.csv) · [低评对比](results/delay_review_summary.csv) · [限定回答时间后的低评对比](results/delay_review_after_delivery.csv)

## 分析流程与个人贡献

- **数据整理。** 使用订单、客户、评价三张表。先检查重复评价，按每笔订单最后一条回答记录选取评分，再在 SQLite 中建立一单一行的视图，核对主键唯一性和关联覆盖率。
- **指标设计与验算。** 定义履约有效样本、超时、低评及评价覆盖率。用 SQL 与 Pandas 分别计算关键指标，对照分子、分母和结果，并抽查同日送达、超时、缺送达和缺评价的订单。
- **异常分析与展示。** 按下单月查看趋势，按客户州分解 2 月至 3 月的超时率变化，调整评价时间样本复核低评差距。使用 Power BI 制作包含州筛选、月度趋势和订单明细下钻的看板。

## 口径与限制

- 超时按自然日判断。实际送达日期晚于预计送达日期即为超时，同日送达计为准时。未送达或日期未通过校验的订单不进入超时率分母。
- 评价缺失的订单计入评价覆盖率分母，有有效评分的订单用于低评率计算。评价回答时间用于样本复核，其业务含义仍需进一步验证。
- 主分析选择观察期相对充分的下单月份。数据抽取日未知，已送达样本可能遗漏尚未完成但已超时的订单。
- 州级变化拆解用于识别排查优先级。需要补充卖家、物流线路、承运商等信息，才能进一步定位履约环节。

## 复现

从 [Kaggle 的 Olist 数据集](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce) 解压并将以下三个文件放在仓库根目录：

- `olist_orders_dataset.csv`
- `olist_customers_dataset.csv`
- `olist_order_reviews_dataset.csv`

使用 Python 3.8–3.11。建议在虚拟环境中安装依赖，然后依次运行：

```bash
python -m pip install -r requirements.txt
python create_database.py
python create_analysis_view.py
python check_metrics.py
python calculate_metrics.py
python verify_metrics_sql.py
python monthly_analysis.py
python state_analysis.py
python delay_review_analysis.py
```

脚本在本地生成 `olist.db` 和 `outputs/`。运行 `python preview_bi_data.py` 可额外生成 Power BI 的本地导入文件。仓库的 `results/` 提供图表和汇总结果。原始数据的使用条件参见数据集页面。
