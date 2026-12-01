import sqlite3
from pathlib import Path

import pandas as pd


project_dir = Path(__file__).resolve().parent
db_path = project_dir / "olist.db"

if not db_path.is_file():
    raise FileNotFoundError(f"找不到数据库：{db_path}")

sql = """
WITH valid_orders AS (
    SELECT
        strftime('%Y-%m', order_purchase_timestamp) AS purchase_month,
        customer_state,
        CASE
            WHEN date(order_delivered_customer_date)
                 > date(order_estimated_delivery_date)
            THEN 1
            ELSE 0
        END AS is_late
    FROM order_analysis
    WHERE order_purchase_timestamp >= '2018-02-01'
      AND order_purchase_timestamp < '2018-04-01'

      -- 沿用此前超时率的有效样本口径
      AND order_status = 'delivered'
      AND julianday(order_purchase_timestamp) IS NOT NULL
      AND julianday(order_delivered_customer_date) IS NOT NULL
      AND julianday(order_estimated_delivery_date) IS NOT NULL
      AND julianday(order_delivered_customer_date)
          >= julianday(order_purchase_timestamp)
      AND date(order_estimated_delivery_date)
          >= date(order_purchase_timestamp)
)
SELECT
    purchase_month,
    customer_state,
    COUNT(*) AS valid_orders,
    SUM(is_late) AS late_orders,
    ROUND(
        100.0 * SUM(is_late) / COUNT(*),
        2
    ) AS late_rate_pct
FROM valid_orders
GROUP BY purchase_month, customer_state
ORDER BY customer_state, purchase_month;
"""

with sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True) as conn:
    state_monthly = pd.read_sql_query(sql, conn)

print("========== 各州月度履约表现 ==========")
print(state_monthly.to_string(index=False))
# 提取两个购买月份的数据
feb = (
    state_monthly.loc[
        state_monthly["purchase_month"].eq("2018-02"),
        ["customer_state", "valid_orders", "late_orders"],
    ]
    .rename(columns={
        "valid_orders": "feb_orders",
        "late_orders": "feb_late",
    })
)

mar = (
    state_monthly.loc[
        state_monthly["purchase_month"].eq("2018-03"),
        ["customer_state", "valid_orders", "late_orders"],
    ]
    .rename(columns={
        "valid_orders": "mar_orders",
        "late_orders": "mar_late",
    })
)

# 同一个州的两个月并排；外连接避免默默丢掉只在一个月出现的州
comparison = feb.merge(
    mar,
    on="customer_state",
    how="outer",
    validate="one_to_one",
    indicator=True,
)

if not comparison["_merge"].eq("both").all():
    raise ValueError("有州只在一个月出现，需要先确定如何处理。")

comparison = comparison.drop(columns="_merge")

# 占比的分母：各月全部有效履约订单
comparison["feb_share_pct"] = (
    comparison["feb_orders"] / comparison["feb_orders"].sum() * 100
)
comparison["mar_share_pct"] = (
    comparison["mar_orders"] / comparison["mar_orders"].sum() * 100
)

# 从原始计数重新计算，避免使用已四舍五入的比率
comparison["feb_rate_pct"] = (
    comparison["feb_late"] / comparison["feb_orders"] * 100
)
comparison["mar_rate_pct"] = (
    comparison["mar_late"] / comparison["mar_orders"] * 100
)

comparison["share_change_pp"] = (
    comparison["mar_share_pct"] - comparison["feb_share_pct"]
)
comparison["rate_change_pp"] = (
    comparison["mar_rate_pct"] - comparison["feb_rate_pct"]
)

columns = [
    "customer_state",
    "feb_orders", "mar_orders",
    "feb_share_pct", "mar_share_pct", "share_change_pp",
    "feb_rate_pct", "mar_rate_pct", "rate_change_pp",
]

print("\n========== 两个月的州级对比 ==========")
print(
    comparison[columns]
    .sort_values("mar_orders", ascending=False)
    .round(2)
    .to_string(index=False)
)
# 第三步：计算贡献
# 使用未四舍五入的comparison，不能用打印出来的两位小数重新计算

# 结构贡献：占比变化 × 2月超时率
comparison["structure_pp"] = (
    comparison["share_change_pp"]
    * comparison["feb_rate_pct"]
    / 100
)

# 州内贡献：3月占比 × 州内超时率变化
comparison["within_state_pp"] = (
    comparison["mar_share_pct"]
    * comparison["rate_change_pp"]
    / 100
)

comparison["total_contribution_pp"] = (
    comparison["structure_pp"]
    + comparison["within_state_pp"]
)

# 从各州原始计数计算整体超时率
feb_rate = comparison["feb_late"].sum() / comparison["feb_orders"].sum()
mar_rate = comparison["mar_late"].sum() / comparison["mar_orders"].sum()

print("\n========== 整体变化拆解 ==========")
print(f"2月整体超时率：{feb_rate:.2%}")
print(f"3月整体超时率：{mar_rate:.2%}")
print(f"实际变化：{(mar_rate - feb_rate) * 100:.4f} 个百分点")

print(
    f"结构变化贡献："
    f"{comparison['structure_pp'].sum():.4f} 个百分点"
)
print(
    f"州内变化贡献："
    f"{comparison['within_state_pp'].sum():.4f} 个百分点"
)
print(
    f"两项贡献合计："
    f"{comparison['total_contribution_pp'].sum():.4f} 个百分点"
)

result_columns = [
    "customer_state",
    "feb_orders",
    "mar_orders",
    "structure_pp",
    "within_state_pp",
    "total_contribution_pp",
]

print("\n========== 各州贡献：从大到小 ==========")
print(
    comparison[result_columns]
    .sort_values("total_contribution_pp", ascending=False)
    .round(4)
    .to_string(index=False)
)
output_dir = project_dir / "outputs"
output_dir.mkdir(parents=True, exist_ok=True)

output_path = output_dir / "state_change_decomposition.csv"

comparison.sort_values(
    "total_contribution_pp", ascending=False
).to_csv(output_path, index=False, encoding="utf-8-sig")

print("州级拆解结果已保存：", output_path)