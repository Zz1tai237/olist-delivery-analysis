from pathlib import Path
import sqlite3
import pandas as pd

# 数据库与当前代码文件放在同一个目录
db_path = Path(__file__).resolve().parent / "olist.db"

# 避免路径写错时意外创建空数据库
if not db_path.exists():
    raise FileNotFoundError(f"找不到数据库：{db_path}")

with sqlite3.connect(db_path) as conn:
    orders = pd.read_sql_query(
        """
        SELECT
            order_id,
            order_status,
            order_purchase_timestamp,
            order_delivered_customer_date,
            order_estimated_delivery_date,
            review_score
        FROM order_analysis
        """,
        conn
    )

print("读取订单行数：", len(orders))
print("不同订单数：", orders["order_id"].nunique())
print("重复订单编号数：", orders["order_id"].duplicated().sum())
# 1. 将日期字段转换为日期时间类型
date_columns = [
    "order_purchase_timestamp",
    "order_delivered_customer_date",
    "order_estimated_delivery_date"
]

for col in date_columns:
    orders[col] = pd.to_datetime(orders[col], errors="coerce")

purchase = orders["order_purchase_timestamp"]
actual = orders["order_delivered_customer_date"]
estimated = orders["order_estimated_delivery_date"]

# 2. 沿用之前的有效履约样本口径
valid_mask = (
    orders["order_status"].eq("delivered")
    & purchase.notna()
    & actual.notna()
    & estimated.notna()
    & actual.ge(purchase)
    & estimated.dt.normalize().ge(purchase.dt.normalize())
)

delivery = orders.loc[valid_mask].copy()

# 3. 按日期比较：同日送达不算超时
delivery["is_late"] = (
    delivery["order_delivered_customer_date"].dt.normalize()
    > delivery["order_estimated_delivery_date"].dt.normalize()
)

print("有效履约订单数：", len(delivery))
print("超时订单数：", delivery["is_late"].sum())
print("未超时订单数：", (~delivery["is_late"]).sum())
# 将评分转换为数字，无法转换的值记为 NaN
score = pd.to_numeric(delivery["review_score"], errors="coerce")

# 有效评分：整数1—5；低评分：1—2
delivery["has_valid_review"] = score.isin([1, 2, 3, 4, 5])
delivery["is_low_review"] = score.isin([1, 2])

# 按是否超时分组统计
review_summary = (
    delivery.groupby("is_late")
    .agg(
        valid_orders=("order_id", "size"),
        reviewed_orders=("has_valid_review", "sum"),
        low_review_orders=("is_low_review", "sum")
    )
    .reset_index()
)

print(review_summary.to_string(index=False))
# 评价覆盖率：有效评分订单数 ÷ 该组全部有效履约订单数
review_summary["review_coverage_pct"] = (
    review_summary["reviewed_orders"]
    / review_summary["valid_orders"]
    * 100
)

# 低评率：低评分订单数 ÷ 该组有效评分订单数
review_summary["low_review_rate_pct"] = (
    review_summary["low_review_orders"]
    / review_summary["reviewed_orders"]
    * 100
)

print(review_summary.round(2).to_string(index=False))
output_dir = db_path.parent / "outputs"
output_dir.mkdir(parents=True, exist_ok=True)

output_path = output_dir / "delay_review_summary.csv"

review_summary.to_csv(
    output_path,
    index=False,
    encoding="utf-8-sig"
)

print("结果已保存到：", output_path)
# 读取评价时间
with sqlite3.connect(db_path) as conn:
    review_times = pd.read_sql_query(
        """
        SELECT
            order_id,
            review_creation_date,
            review_answer_timestamp
        FROM order_analysis
        """,
        conn
    )

# 关联到已有的有效履约订单
delivery = delivery.merge(
    review_times,
    on="order_id",
    how="left",
    validate="one_to_one"
)

# 转换时间格式
for col in ["review_creation_date", "review_answer_timestamp"]:
    delivery[col] = pd.to_datetime(delivery[col], errors="coerce")

# 只在有有效评分的订单中检查评价时间
reviewed = delivery.loc[delivery["has_valid_review"]].copy()

actual_time = reviewed["order_delivered_customer_date"]

for col in ["review_creation_date", "review_answer_timestamp"]:
    time = reviewed[col]

    print(f"\n========== {col} ==========")
    print("有效评分订单数：", len(reviewed))
    print("时间缺失或无法解析：", time.isna().sum())
    print("早于实际送达时间：", (time < actual_time).sum())
    print("等于实际送达时间：", (time == actual_time).sum())
    print("晚于实际送达时间：", (time > actual_time).sum())
    # 新建复核样本，不修改原来的 reviewed
after_delivery = reviewed.loc[
    reviewed["review_answer_timestamp"]
    > reviewed["order_delivered_customer_date"]
].copy()

timing_summary = (
    after_delivery.groupby("is_late")
    .agg(
        reviewed_orders=("order_id", "size"),
        low_review_orders=("is_low_review", "sum")
    )
    .reset_index()
)

timing_summary["low_review_rate_pct"] = (
    timing_summary["low_review_orders"]
    / timing_summary["reviewed_orders"]
    * 100
)

print("回答时间晚于送达的有效评分订单数：", len(after_delivery))
print(timing_summary.round(2).to_string(index=False))
timing_path = db_path.parent / "outputs" / "delay_review_after_delivery.csv"
timing_path.parent.mkdir(parents=True, exist_ok=True)

timing_summary.to_csv(
    timing_path,
    index=False,
    encoding="utf-8-sig"
)

print("评价时间复核结果已保存到：", timing_path)
