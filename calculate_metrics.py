import sqlite3
from pathlib import Path

import pandas as pd


# 数据库位于当前代码文件所在目录
project_dir = Path(__file__).resolve().parent
db_path = project_dir / "olist.db"

if not db_path.is_file():
    raise FileNotFoundError(f"找不到数据库：{db_path}")

# 只读连接
with sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True) as conn:
    orders = pd.read_sql_query(
        """
        SELECT
            order_id,
            order_status,
            order_purchase_timestamp,
            order_delivered_customer_date,
            order_estimated_delivery_date,
            review_score
        FROM order_analysis;
        """,
        conn,
    )

print("读取订单行数：", len(orders))
print("不同订单数：", orders["order_id"].nunique())
print("重复订单编号数：", orders["order_id"].duplicated().sum())
# 2. 将时间文本转换为日期时间
date_columns = [
    "order_purchase_timestamp",
    "order_delivered_customer_date",
    "order_estimated_delivery_date",
]

for column in date_columns:
    orders[column] = pd.to_datetime(
        orders[column],
        errors="coerce",
    )

purchase = orders["order_purchase_timestamp"]
delivered = orders["order_delivered_customer_date"]
estimated = orders["order_estimated_delivery_date"]


# 3. 平均送达时长的有效样本条件
duration_mask = (
    orders["order_status"].eq("delivered")
    & purchase.notna()
    & delivered.notna()
    & (delivered >= purchase)
)

# 超时率还需要预计送达日期有效且合理
lateness_mask = (
    duration_mask
    & estimated.notna()
    & (estimated.dt.normalize() >= purchase.dt.normalize())
)

print("\n平均送达时长有效样本数：", int(duration_mask.sum()))
print("超时率有效样本数：", int(lateness_mask.sum()))
# 4. 计算有效订单的送达时长，单位为天
delivery_days = (
    delivered.loc[duration_mask]
    - purchase.loc[duration_mask]
).dt.total_seconds() / 86400

avg_delivery_days = delivery_days.mean()

print("\n========== 平均送达时长 ==========")
print("参与统计的订单数：", len(delivery_days))
print(f"平均送达时长：{avg_delivery_days:.2f} 天")
# 5. 计算超时订单数和超时率
# 按自然日期比较：同一天送达不算超时
late_orders = (
    delivered.loc[lateness_mask].dt.normalize()
    > estimated.loc[lateness_mask].dt.normalize()
)

lateness_sample_count = int(lateness_mask.sum())
late_order_count = int(late_orders.sum())

late_rate = (
    late_order_count / lateness_sample_count
    if lateness_sample_count > 0
    else float("nan")
)

print("\n========== 已送达订单超时率 ==========")
print("参与统计的订单数（分母）：", lateness_sample_count)
print("超时订单数（分子）：", late_order_count)
print(f"已送达订单超时率：{late_rate:.2%}")
# 6. 检查并选取有效评分：整数1—5
score = pd.to_numeric(orders["review_score"], errors="coerce")

valid_score_mask = (
    score.notna()
    & score.between(1, 5)
    & score.mod(1).eq(0)
)

low_score_mask = valid_score_mask & score.isin([1, 2])

valid_review_count = int(valid_score_mask.sum())
low_review_count = int(low_score_mask.sum())
total_order_count = len(orders)

# 整体低评率：分母是有有效评分的订单
low_review_rate = (
    low_review_count / valid_review_count
    if valid_review_count > 0
    else float("nan")
)

# 整体评价覆盖率：分母是全部订单
review_coverage_rate = (
    valid_review_count / total_order_count
    if total_order_count > 0
    else float("nan")
)

print("\n========== 整体低评率 ==========")
print("有效评分订单数（分母）：", valid_review_count)
print("低评分订单数（分子）：", low_review_count)
print(f"整体低评率：{low_review_rate:.2%}")

print("\n========== 整体评价覆盖率 ==========")
print("全部订单数（分母）：", total_order_count)
print("有效评分订单数（分子）：", valid_review_count)
print(f"整体评价覆盖率：{review_coverage_rate:.2%}")
# 7. 整理五项指标，保留样本数、分子、分母及未四舍五入的指标值
metrics_summary = pd.DataFrame([
    {
        "指标名称": "总订单数",
        "样本数": total_order_count,
        "分子": None,
        "分母": None,
        "指标值": total_order_count,
        "单位": "笔",
    },
    {
        "指标名称": "平均送达时长",
        "样本数": len(delivery_days),
        "分子": None,
        "分母": None,
        "指标值": avg_delivery_days,
        "单位": "天",
    },
    {
        "指标名称": "已送达订单超时率",
        "样本数": lateness_sample_count,
        "分子": late_order_count,
        "分母": lateness_sample_count,
        "指标值": late_rate * 100,
        "单位": "%",
    },
    {
        "指标名称": "整体低评率",
        "样本数": valid_review_count,
        "分子": low_review_count,
        "分母": valid_review_count,
        "指标值": low_review_rate * 100,
        "单位": "%",
    },
    {
        "指标名称": "整体评价覆盖率",
        "样本数": total_order_count,
        "分子": valid_review_count,
        "分母": total_order_count,
        "指标值": review_coverage_rate * 100,
        "单位": "%",
    },
])

# 使用可空整数类型，让数量列显示为整数，空值仍保留
for column in ["样本数", "分子", "分母"]:
    metrics_summary[column] = metrics_summary[column].astype("Int64")

# 创建输出文件夹并保存
output_dir = project_dir / "outputs"
output_dir.mkdir(parents=True, exist_ok=True)

output_path = output_dir / "metrics_summary.csv"

metrics_summary.to_csv(
    output_path,
    index=False,
    encoding="utf-8-sig",
)

print("\n========== 指标结果已保存 ==========")
print("保存位置：", output_path)
print("指标数量：", len(metrics_summary))
