import sqlite3
from pathlib import Path

import pandas as pd

# 1. 读取三张原始表
base_dir = Path(__file__).resolve().parent

orders = pd.read_csv(base_dir / "olist_orders_dataset.csv")
customers = pd.read_csv(base_dir / "olist_customers_dataset.csv")
reviews = pd.read_csv(base_dir / "olist_order_reviews_dataset.csv")

# 2. 创建检查副本，转换回答时间
review_time_check = reviews.copy()

review_time_check["answer_time"] = pd.to_datetime(
    review_time_check["review_answer_timestamp"],
    errors="coerce"
)

# 时间无效时先停止，避免遗漏记录
if review_time_check["answer_time"].isna().any():
    raise ValueError("存在缺失或无法解析的回答时间，需要先检查。")

# 3. 为每条评价找出：所属订单的最晚回答时间
latest_time = (
    review_time_check
    .groupby("order_id")["answer_time"]
    .transform("max")
)

# 4. 筛选回答时间等于该订单最晚时间的记录
order_reviews_latest = review_time_check.loc[
    review_time_check["answer_time"].eq(latest_time)
].copy()

# 最晚时间并列时先停止，不随意选择
if order_reviews_latest["order_id"].duplicated().any():
    raise ValueError("存在最晚回答时间并列的订单，需要先确定处理规则。")

# 5. 核对结果
print("订单级评价表行数：", len(order_reviews_latest))
print("不同订单数：",
      order_reviews_latest["order_id"].nunique())
# 数据库保存在当前脚本所在文件夹
db_path = base_dir / "olist.db"

with sqlite3.connect(db_path) as conn:
    orders.to_sql(
        "orders_raw", conn,
        if_exists="replace", index=False
    )

    customers.to_sql(
        "customers_raw", conn,
        if_exists="replace", index=False
    )

    order_reviews_latest.to_sql(
        "reviews_latest", conn,
        if_exists="replace", index=False
    )

print("数据库保存位置：", db_path)
with sqlite3.connect(db_path) as conn:
    query = """
    SELECT
        'orders_raw' AS table_name,
        COUNT(*) AS row_count
    FROM orders_raw

    UNION ALL

    SELECT 'customers_raw', COUNT(*)
    FROM customers_raw

    UNION ALL

    SELECT 'reviews_latest', COUNT(*)
    FROM reviews_latest;
    """

    print(pd.read_sql_query(query, conn).to_string(index=False))

    query = """
    SELECT
        COUNT(*) AS row_count,
        COUNT(DISTINCT order_id) AS unique_orders
    FROM reviews_latest;
    """

    print(pd.read_sql_query(query, conn).to_string(index=False))
