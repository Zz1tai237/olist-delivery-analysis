import sqlite3
from pathlib import Path
import pandas as pd


project_dir = Path(__file__).resolve().parent
db_path = project_dir / "olist.db"

if not db_path.is_file():
    raise FileNotFoundError(f"找不到数据库：{db_path}")

sql = """
SELECT
    strftime('%Y-%m', order_purchase_timestamp) AS purchase_month,
    COUNT(*) AS total_orders
FROM order_analysis
GROUP BY strftime('%Y-%m', order_purchase_timestamp)
ORDER BY purchase_month;
"""

with sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True) as conn:
    monthly = pd.read_sql_query(sql, conn)

print("========== 各下单月份的订单数 ==========")
print(monthly.to_string(index=False))

print("\n月度订单数合计：", monthly["total_orders"].sum())
# 按下单月份统计履约表现
monthly_sql = """
WITH flagged AS (
    SELECT
        strftime('%Y-%m', order_purchase_timestamp) AS purchase_month,

        CASE
            WHEN order_status = 'delivered'
             AND julianday(order_purchase_timestamp) IS NOT NULL
             AND julianday(order_delivered_customer_date) IS NOT NULL
             AND julianday(order_estimated_delivery_date) IS NOT NULL
             AND julianday(order_delivered_customer_date)
                 >= julianday(order_purchase_timestamp)
             AND date(order_estimated_delivery_date)
                 >= date(order_purchase_timestamp)
            THEN 1
            ELSE 0
        END AS valid_delivery,

        CASE
            WHEN date(order_delivered_customer_date)
                 > date(order_estimated_delivery_date)
            THEN 1
            ELSE 0
        END AS is_late

    FROM order_analysis
),
monthly_counts AS (
    SELECT
        purchase_month,
        COUNT(*) AS total_orders,
        SUM(valid_delivery) AS valid_delivery_orders,
        SUM(CASE
            WHEN valid_delivery = 1 AND is_late = 1 THEN 1
            ELSE 0
        END) AS late_orders
    FROM flagged
    GROUP BY purchase_month
)
SELECT
    *,
    ROUND(
        100.0 * late_orders / NULLIF(valid_delivery_orders, 0),
        2
    ) AS late_rate_pct
FROM monthly_counts
ORDER BY purchase_month;
"""

with sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True) as conn:
    monthly_metrics = pd.read_sql_query(monthly_sql, conn)

print("\n========== 月度履约指标 ==========")
print(monthly_metrics.to_string(index=False))
coverage_sql = """
SELECT
    strftime('%Y-%m', order_purchase_timestamp) AS purchase_month,
    MIN(date(order_purchase_timestamp)) AS first_purchase_date,
    MAX(date(order_purchase_timestamp)) AS last_purchase_date,
    MAX(date(order_estimated_delivery_date)) AS latest_estimated_date,
    COUNT(CASE
        WHEN order_status <> 'delivered' THEN 1
    END) AS non_delivered_orders
FROM order_analysis
GROUP BY strftime('%Y-%m', order_purchase_timestamp)
ORDER BY purchase_month;
"""

with sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True) as conn:
    coverage = pd.read_sql_query(coverage_sql, conn)

print("\n========== 月份覆盖检查 ==========")
print(coverage.to_string(index=False))
# 第一版主分析区间：2017年2月至2018年7月
analysis_monthly = monthly_metrics.loc[
    monthly_metrics["purchase_month"].between(
        "2017-02", "2018-07"
    )
].copy()

output_dir = project_dir / "outputs"
output_dir.mkdir(parents=True, exist_ok=True)

output_path = output_dir / "monthly_metrics_main.csv"

analysis_monthly.to_csv(
    output_path,
    index=False,
    encoding="utf-8-sig",
)

print("\n========== 主分析月度表 ==========")
print(analysis_monthly.to_string(index=False))
print("\n月份数量：", len(analysis_monthly))
print("保存位置：", output_path)
import matplotlib.pyplot as plt
from matplotlib.ticker import PercentFormatter

# 按月份排序，确保折线顺序正确
plot_data = analysis_monthly.sort_values("purchase_month").copy()

chart_settings = [
    (
        "total_orders",
        "Monthly order volume",
        "Orders",
        "monthly_order_volume.png",
    ),
    (
        "late_rate_pct",
        "Late-delivery rate among eligible delivered orders",
        "Late-delivery rate",
        "monthly_late_rate.png",
    ),
]

for column, title, ylabel, filename in chart_settings:
    fig, ax = plt.subplots(figsize=(12, 5))

    ax.plot(
        plot_data["purchase_month"],
        plot_data[column],
        marker="o",
        linewidth=1.5,
    )

    ax.set_title(title)
    ax.set_xlabel("Purchase month")
    ax.set_ylabel(ylabel)
    ax.set_ylim(bottom=0)
    ax.tick_params(axis="x", rotation=45)
    ax.grid(axis="y", alpha=0.3)

    if column == "late_rate_pct":
        # 数据中6.77表示6.77%，所以使用xmax=100
        ax.yaxis.set_major_formatter(PercentFormatter(xmax=100))

    fig.tight_layout()

    chart_path = output_dir / filename
    fig.savefig(chart_path, dpi=150, bbox_inches="tight")
    print("图表已保存：", chart_path)

    plt.close(fig)
