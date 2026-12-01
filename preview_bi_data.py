import sqlite3
from contextlib import closing
from pathlib import Path

import pandas as pd


project_dir = Path(__file__).resolve().parent
db_path = project_dir / "olist.db"
output_path = project_dir / "outputs" / "bi_order_data.csv"

sql = """
WITH base AS (
    SELECT
        order_id,
        DATE(order_purchase_timestamp) AS purchase_date,
        customer_state,
        order_status,
        order_estimated_delivery_date,
        order_delivered_customer_date,
        review_score,
        review_answer_timestamp,

        CASE
            WHEN order_status = 'delivered'
             AND JULIANDAY(order_delivered_customer_date)
                 >= JULIANDAY(order_purchase_timestamp)
             AND DATE(order_estimated_delivery_date)
                 >= DATE(order_purchase_timestamp)
            THEN 1
            ELSE 0
        END AS is_valid_delivery,

        CASE
            WHEN review_score IN (1, 2, 3, 4, 5) THEN 1
            ELSE 0
        END AS has_valid_review

    FROM order_analysis
),
with_delay AS (
    SELECT
        base.*,
        CASE
            WHEN is_valid_delivery = 1 THEN CAST(
                JULIANDAY(DATE(order_delivered_customer_date))
                - JULIANDAY(DATE(order_estimated_delivery_date))
                AS INTEGER
            )
        END AS delivery_days_vs_estimate
    FROM base
)
SELECT
    with_delay.*,

    CASE
        WHEN delivery_days_vs_estimate > 0 THEN 1
        WHEN delivery_days_vs_estimate <= 0 THEN 0
    END AS is_late,

    CASE
        WHEN review_score IN (1, 2) THEN 1
        WHEN has_valid_review = 1 THEN 0
    END AS is_low_review

FROM with_delay;
"""

# 1. 以只读方式连接 SQLite，执行 SQL 并读取全量结果
with closing(sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True)) as conn:
    orders = pd.read_sql_query(sql, conn)

# 2. 保留整数标记和缺失值，避免导出成 1.0、0.0
integer_columns = [
    "review_score",
    "is_valid_delivery",
    "has_valid_review",
    "delivery_days_vs_estimate",
    "is_late",
    "is_low_review",
]
for column in integer_columns:
    orders[column] = orders[column].astype("Int64")

# 3. 与之前已核对的结果对照
checks = [
    ("总订单行数", len(orders), 99_441),
    ("不同订单数", orders["order_id"].nunique(), 99_441),
    ("有效履约订单数", orders["is_valid_delivery"].sum(), 96_470),
    ("超时订单数", orders["is_late"].eq(1).sum(), 6_534),
    ("有效评分订单数", orders["has_valid_review"].sum(), 98_673),
]

print("========== 全量数据检查 ==========")
for label, actual, expected in checks:
    print(f"{label}：{actual:,}（预期 {expected:,}）")

failed_checks = [label for label, actual, expected in checks if actual != expected]
if failed_checks:
    raise ValueError("核对未通过，已停止导出：" + "、".join(failed_checks))

# 4. 导出 Power BI 输入文件
output_path.parent.mkdir(parents=True, exist_ok=True)
orders.to_csv(output_path, index=False, encoding="utf-8-sig")

print("\n========== 导出成功 ==========")
print(output_path)