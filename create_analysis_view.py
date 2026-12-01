import sqlite3
from pathlib import Path

db_path = Path(__file__).resolve().parent / "olist.db"

if not db_path.is_file():
    raise FileNotFoundError(f"找不到数据库：{db_path}")

# mode=rw：打开已有数据库，不会误创建空数据库
with sqlite3.connect(db_path.as_uri() + "?mode=rw", uri=True) as conn:
    existing = conn.execute("""
        SELECT type
        FROM sqlite_master
        WHERE name = 'order_analysis';
    """).fetchone()

    if existing and existing[0] != "view":
        raise ValueError(
            "order_analysis 已存在且不是视图，请先确认它的用途。"
        )

    with conn:
        conn.execute("BEGIN;")
        conn.execute("DROP VIEW IF EXISTS order_analysis;")

        conn.execute("""
            CREATE VIEW order_analysis AS
            SELECT
                o.order_id,
                o.customer_id,
                o.order_status,
                o.order_purchase_timestamp,
                o.order_approved_at,
                o.order_delivered_carrier_date,
                o.order_delivered_customer_date,
                o.order_estimated_delivery_date,

                c.customer_id AS matched_customer_id,
                c.customer_unique_id,
                c.customer_zip_code_prefix,
                c.customer_city,
                c.customer_state,

                r.order_id AS matched_review_order_id,
                r.review_id,
                r.review_score,
                r.review_comment_title,
                r.review_comment_message,
                r.review_creation_date,
                r.review_answer_timestamp,
                r.answer_time

            FROM orders_raw AS o
            LEFT JOIN customers_raw AS c
                ON o.customer_id = c.customer_id
            LEFT JOIN reviews_latest AS r
                ON o.order_id = r.order_id;
        """)

        result = conn.execute("""
            SELECT
                COUNT(*),
                COUNT(DISTINCT order_id),
                COUNT(DISTINCT CASE
                    WHEN matched_customer_id IS NULL THEN order_id
                END),
                COUNT(DISTINCT CASE
                    WHEN matched_review_order_id IS NULL THEN order_id
                END)
            FROM order_analysis;
        """).fetchone()

        expected = (99441, 99441, 0, 768)

        if result != expected:
            raise ValueError(
                f"核对未通过，视图更新将回滚。"
                f"实际结果：{result}；预期：{expected}"
            )

    print("视图 order_analysis 已保存，四项检查全部通过。")

    labels = [
        "总行数",
        "不同订单数",
        "未匹配客户的订单数",
        "未匹配评价的订单数",
    ]

    for label, value in zip(labels, result):
        print(f"{label}：{value}")
