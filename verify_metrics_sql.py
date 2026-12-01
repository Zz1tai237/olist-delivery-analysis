import sqlite3
from pathlib import Path


project_dir = Path(__file__).resolve().parent
db_path = project_dir / "olist.db"

if not db_path.is_file():
    raise FileNotFoundError(f"找不到数据库：{db_path}")

sql = """
SELECT
    COUNT(*) AS total_orders,

    COUNT(CASE
        WHEN review_score IN (1, 2, 3, 4, 5)
        THEN 1
    END) AS valid_review_orders,

    COUNT(CASE
        WHEN review_score IN (1, 2)
        THEN 1
    END) AS low_review_orders

FROM order_analysis;
"""

with sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True) as conn:
    result = conn.execute(sql).fetchone()

checks = [
    ("总订单数", result[0], 99441),
    ("有效评分订单数", result[1], 98673),
    ("低评分订单数", result[2], 14494),
]

for name, actual, expected in checks:
    status = "通过" if actual == expected else "需要检查"
    print(f"{name}：{actual}，Pandas结果：{expected} → {status}")
    # 核对履约样本和超时订单数
delivery_sql = """
WITH valid_delivery AS (
    SELECT
        order_id,
        order_delivered_customer_date AS actual_delivery,
        order_estimated_delivery_date AS estimated_delivery
    FROM order_analysis
    WHERE order_status = 'delivered'

      -- 日期可解析；缺失或无法解析时返回NULL，不会通过条件
      AND julianday(order_purchase_timestamp) IS NOT NULL
      AND julianday(order_delivered_customer_date) IS NOT NULL
      AND julianday(order_estimated_delivery_date) IS NOT NULL

      -- 实际送达不能早于下单：比较完整时间
      AND julianday(order_delivered_customer_date)
          >= julianday(order_purchase_timestamp)

      -- 预计送达不能早于下单日期：比较自然日期
      AND date(order_estimated_delivery_date)
          >= date(order_purchase_timestamp)
)
SELECT
    COUNT(*) AS valid_delivery_orders,
    COUNT(CASE
        WHEN date(actual_delivery) > date(estimated_delivery)
        THEN 1
    END) AS late_orders
FROM valid_delivery;
"""

with sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True) as conn:
    delivery_result = conn.execute(delivery_sql).fetchone()

delivery_checks = [
    ("超时率有效样本数", delivery_result[0], 96470),
    ("超时订单数", delivery_result[1], 6534),
]

print("\n========== 履约指标核对 ==========")

for name, actual, expected in delivery_checks:
    status = "通过" if actual == expected else "需要检查"
    print(f"{name}：{actual}，Pandas结果：{expected} → {status}")
    import pandas as pd


# SQL：计算平均送达时长，沿用平均时长的样本口径
duration_sql = """
SELECT
    COUNT(*) AS sample_count,
    AVG(
        julianday(order_delivered_customer_date)
        - julianday(order_purchase_timestamp)
    ) AS avg_delivery_days
FROM order_analysis
WHERE order_status = 'delivered'
  AND julianday(order_purchase_timestamp) IS NOT NULL
  AND julianday(order_delivered_customer_date) IS NOT NULL
  AND julianday(order_delivered_customer_date)
      >= julianday(order_purchase_timestamp);
"""

with sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True) as conn:
    sql_count, sql_avg = conn.execute(duration_sql).fetchone()

    # Pandas：独立按相同口径计算
    data = pd.read_sql_query(
        """
        SELECT
            order_status,
            order_purchase_timestamp,
            order_delivered_customer_date
        FROM order_analysis;
        """,
        conn,
    )

purchase = pd.to_datetime(
    data["order_purchase_timestamp"], errors="coerce"
)
delivered = pd.to_datetime(
    data["order_delivered_customer_date"], errors="coerce"
)

valid = (
    data["order_status"].eq("delivered")
    & purchase.notna()
    & delivered.notna()
    & (delivered >= purchase)
)

pandas_count = int(valid.sum())
pandas_avg = (
    (delivered.loc[valid] - purchase.loc[valid])
    .dt.total_seconds()
    .div(86400)
    .mean()
)

# 两种时间计算方法可能有极小浮点误差
difference = abs(sql_avg - pandas_avg)
passed = sql_count == pandas_count and difference < 1e-6

print("\n========== 平均送达时长核对 ==========")
print("SQL样本数：", sql_count)
print("Pandas样本数：", pandas_count)
print(f"SQL平均时长：{sql_avg:.10f} 天")
print(f"Pandas平均时长：{pandas_avg:.10f} 天")
print(f"差值：{difference:.12f} 天")
print("核对结果：", "通过" if passed else "需要检查")
# 抽查4类订单，每类1笔
sample_queries = [
    (
        "① 同日送达：不应算超时",
        """
        order_status = 'delivered'
        AND julianday(order_delivered_customer_date)
            >= julianday(order_purchase_timestamp)
        AND date(order_estimated_delivery_date)
            >= date(order_purchase_timestamp)
        AND date(order_delivered_customer_date)
            = date(order_estimated_delivery_date)
        """
    ),
    (
        "② 超时送达：应计入超时订单",
        """
        order_status = 'delivered'
        AND julianday(order_delivered_customer_date)
            >= julianday(order_purchase_timestamp)
        AND date(order_estimated_delivery_date)
            >= date(order_purchase_timestamp)
        AND date(order_delivered_customer_date)
            > date(order_estimated_delivery_date)
        """
    ),
    (
        "③ 状态已送达但缺实际时间：不参与履约指标",
        """
        order_status = 'delivered'
        AND order_delivered_customer_date IS NULL
        """
    ),
    (
        "④ 已送达但无评价：可参与履约，不参与低评率",
        """
        order_status = 'delivered'
        AND julianday(order_delivered_customer_date)
            >= julianday(order_purchase_timestamp)
        AND date(order_estimated_delivery_date)
            >= date(order_purchase_timestamp)
        AND matched_review_order_id IS NULL
        """
    ),
]

with sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True) as conn:
    conn.row_factory = sqlite3.Row

    for title, condition in sample_queries:
        # condition来自上面固定写好的条件，不是外部用户输入
        query = f"""
            SELECT
                order_id,
                order_status,
                order_purchase_timestamp,
                order_delivered_customer_date,
                order_estimated_delivery_date,
                review_score,
                CASE
                    WHEN date(order_delivered_customer_date)
                         > date(order_estimated_delivery_date)
                    THEN '是'
                    WHEN date(order_delivered_customer_date)
                         <= date(order_estimated_delivery_date)
                    THEN '否'
                    ELSE '无法判断'
                END AS 是否超时
            FROM order_analysis
            WHERE {condition}
            ORDER BY order_id
            LIMIT 1;
        """

        row = conn.execute(query).fetchone()

        print(f"\n========== {title} ==========")

        if row is None:
            print("没有找到符合条件的样例。")
        else:
            for field in row.keys():
                print(f"{field}：{row[field]}")