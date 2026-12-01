import sqlite3
from pathlib import Path

import pandas as pd


# 1. 读取订单视图
db_path = Path(__file__).resolve().parent / "olist.db"

if not db_path.is_file():
    raise FileNotFoundError(f"找不到数据库：{db_path}")

with sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True) as conn:
    df = pd.read_sql_query(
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

if df["order_id"].isna().any() or df["order_id"].duplicated().any():
    raise ValueError("订单编号存在缺失或重复，请先检查视图。")

total = len(df)
print(f"全部订单数：{total}")


# 2. 检查日期缺失和转换失败，并转换为日期时间
date_columns = [
    "order_purchase_timestamp",
    "order_delivered_customer_date",
    "order_estimated_delivery_date",
]

print("\n========== 日期字段检查 ==========")

for column in date_columns:
    raw = df[column]

    # NULL、空字符串和纯空格都视为缺失
    missing = (
        raw.isna()
        | raw.astype("string").str.strip().eq("").fillna(False)
    )

    converted = pd.to_datetime(
        raw.mask(missing),
        errors="coerce",
    )

    parse_failed = ~missing & converted.isna()

    print(f"\n字段：{column}")
    print(f"原始缺失数量：{int(missing.sum())}")
    print(f"非空但转换失败数量：{int(parse_failed.sum())}")

    df[column] = converted


purchase = df["order_purchase_timestamp"]
delivered = df["order_delivered_customer_date"]
estimated = df["order_estimated_delivery_date"]

is_delivered = df["order_status"].eq("delivered")

# 完整时间戳：用于检查实际送达是否早于下单
actual_before_purchase = (
    purchase.notna()
    & delivered.notna()
    & (delivered < purchase)
)

# 自然日期：预计送达通常只有日期，不能用零点与下单时刻比较
estimated_before_purchase = (
    purchase.notna()
    & estimated.notna()
    & (estimated.dt.normalize() < purchase.dt.normalize())
)

print("\n========== 时间先后检查 ==========")
print(
    "实际送达早于下单的订单数：",
    int(actual_before_purchase.sum()),
)
print(
    "预计送达日期早于下单日期的订单数：",
    int(estimated_before_purchase.sum()),
)
print(
    "状态为delivered但实际送达时间缺失或无效：",
    int((is_delivered & delivered.isna()).sum()),
)
print(
    "状态非delivered但实际送达时间存在：",
    int((~is_delivered & delivered.notna()).sum()),
)


# 3. 检查评分：有效评分必须是整数1—5
raw_score = df["review_score"]

score_missing = (
    raw_score.isna()
    | raw_score.astype("string").str.strip().eq("").fillna(False)
)

score = pd.to_numeric(
    raw_score.mask(score_missing),
    errors="coerce",
)

score_parse_failed = ~score_missing & score.isna()

valid_score = (
    score.notna()
    & score.between(1, 5)
    & score.mod(1).eq(0)
)

invalid_numeric_score = score.notna() & ~valid_score

print("\n========== 评分检查 ==========")
print("评分缺失的订单数：", int(score_missing.sum()))
print(
    "评分非空但无法转换为数字的订单数：",
    int(score_parse_failed.sum()),
)
print(
    "评分可转为数字但不是整数1—5的订单数：",
    int(invalid_numeric_score.sum()),
)
print("有效评分订单数：", int(valid_score.sum()))


# 4. 按指标字典定义有效样本
# 平均送达时长：已送达、所需时间完整、实际送达不早于下单
valid_duration = (
    is_delivered
    & purchase.notna()
    & delivered.notna()
    & ~actual_before_purchase
)

# 已送达订单超时率：在时长样本基础上，要求预计日期有效且合理
valid_lateness = (
    valid_duration
    & estimated.notna()
    & ~estimated_before_purchase
)

print("\n========== 各指标样本数量 ==========")

sample_definitions = [
    ("平均送达时长", valid_duration),
    ("已送达订单超时率", valid_lateness),
    ("整体低评率", valid_score),
]

for name, mask in sample_definitions:
    valid_count = int(mask.sum())

    print(f"\n指标：{name}")
    print(f"有效样本数（分母）：{valid_count}")
    print(f"不参与该指标的订单数：{total - valid_count}")

print("\n指标：总订单数")
print(f"参与订单数：{total}")
print("不参与订单数：0")

print("\n指标：整体评价覆盖率")
print(f"分母（全部订单）：{total}")
print(f"分子（有效评分订单）：{int(valid_score.sum())}")
print(f"没有有效评分的订单数：{int((~valid_score).sum())}")
print("不参与分母的订单数：0")


# 5. 按顺序解释履约样本减少的原因
# 每一步只检查上一步留下的订单，因此排除数量互不重叠
def print_sample_flow(title, rules):
    remaining = pd.Series(True, index=df.index)

    print(f"\n========== {title} ==========")
    print(f"起始订单数：{total}")

    for description, condition in rules:
        excluded = remaining & ~condition
        remaining = remaining & condition

        print(
            f"{description}：本步不参与 {int(excluded.sum())} 笔，"
            f"剩余 {int(remaining.sum())} 笔"
        )


duration_rules = [
    ("要求状态为delivered", is_delivered),
    ("要求下单时间有效", purchase.notna()),
    ("要求实际送达时间有效", delivered.notna()),
    ("要求实际送达不早于下单", ~actual_before_purchase),
]

print_sample_flow("送达时长样本筛选过程", duration_rules)

print_sample_flow(
    "超时率样本筛选过程",
    duration_rules + [
        ("要求预计送达时间有效", estimated.notna()),
        ("要求预计送达日期不早于下单日期", ~estimated_before_purchase),
    ],
)

print("\n检查结束。以上筛选仅用于统计，原始订单和数据库未修改。")
