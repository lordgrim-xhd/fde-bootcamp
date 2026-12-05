"""expand_eval_set.py —— 把评测集从 18 题扩到 50 题

保留原有 18 题，追加 32 题。所有事实均已对照文档核实。

分类目标：
    事实型   18  （原 6 + 新 12）
    多跳型    8  （原 3 + 新 5）
    对比型    8  （原 3 + 新 5）
    不可答   10  （原 3 + 新 7）
    版本冲突  6  （原 3 + 新 3）
"""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "eval" / "eval_set.json"
DST = ROOT / "eval" / "eval_set.json"

with open(SRC, encoding="utf-8") as f:
    cases = json.load(f)

print(f"原有 {len(cases)} 题")

NEW = [
    # ---------- 事实型 12 题 ----------
    {"id": 19, "type": "事实", "question": "每次迟到最多允许多长时间？",
     "reference": "每次不超过二十分钟，超出部分按事假处理。", "answerable": True},

    {"id": 20, "type": "事实", "question": "工作满二十年，年假有几天？",
     "reference": "累计工作满二十年以上的，年假二十天。", "answerable": True},

    {"id": 21, "type": "事实", "question": "法定节假日加班怎么算？",
     "reference": "法定节假日加班按三倍工资计算，不折算调休。", "answerable": True},

    {"id": 22, "type": "事实", "question": "报销要在费用发生后多少天内提交？",
     "reference": "须在费用发生之日起三十日内提交，逾期不予受理。", "answerable": True},

    {"id": 23, "type": "事实", "question": "业务招待费能报销多少？",
     "reference": "按实际发生额的百分之八十报销，且单次不超过人均三百元。", "answerable": True},

    {"id": 24, "type": "事实", "question": "公积金缴存比例是多少？",
     "reference": "公积金缴存比例为百分之十二。", "answerable": True},

    {"id": 25, "type": "事实", "question": "年终奖什么时候发？",
     "reference": "年终奖于次年一月发放。", "answerable": True},

    {"id": 26, "type": "事实", "question": "新员工的三级安全教育要多少学时？",
     "reference": "累计不少于二十四学时，考核合格方可上岗。", "answerable": True},

    {"id": 27, "type": "事实", "question": "一般安全隐患的整改期限是多久？",
     "reference": "一般隐患由部门自行整改，整改期限不超过七天。", "answerable": True},

    {"id": 28, "type": "事实", "question": "采购金额超过多少必须签订书面合同？",
     "reference": "采购金额超过一万元的必须签订书面合同，且须经法务审核。", "answerable": True},

    {"id": 29, "type": "事实", "question": "电脑密码多久必须更换一次？",
     "reference": "每九十天强制更换一次，且不得与前五次重复。", "answerable": True},

    {"id": 30, "type": "事实", "question": "会议室一次最长能预约多久？",
     "reference": "单次预约不超过两小时，超过两小时的须说明理由。", "answerable": True},

    # ---------- 多跳型 5 题 ----------
    {"id": 31, "type": "多跳", "question": "报销超过两万元需要走什么额外流程？",
     "reference": "超过两万元的，须经总经理办公会审议。", "answerable": True},

    {"id": 32, "type": "多跳", "question": "出差住宿超标了怎么办？",
     "reference": "超标部分由个人承担，特殊情况需提前申请特批；"
                 "因会议指定酒店导致超标的，凭会议通知可全额报销。", "answerable": True},

    {"id": 33, "type": "多跳", "question": "试用期内离职要提前几天通知？",
     "reference": "试用期内提前三日通知。", "answerable": True},

    {"id": 34, "type": "多跳", "question": "紧急采购来不及走流程怎么办？",
     "reference": "可先电话请示，事后三个工作日内补齐单据。", "answerable": True},

    {"id": 35, "type": "多跳", "question": "采购十万元以上的物资要走什么流程？",
     "reference": "须经总经理办公会审议，并做三家比价。", "answerable": True},

    # ---------- 对比型 5 题 ----------
    {"id": 36, "type": "对比", "question": "一线城市和三线城市的住宿标准差多少？",
     "reference": "一线城市每晚不超过六百元，三线及以下不超过三百元，相差三百元。", "answerable": True},

    {"id": 37, "type": "对比", "question": "普通员工和主管的通讯费补贴有什么区别？",
     "reference": "普通员工每月一百元，主管级每月两百元。", "answerable": True},

    {"id": 38, "type": "对比", "question": "一般隐患和重大隐患的整改期限差多少？",
     "reference": "一般隐患不超过七天，重大隐患不超过三十天。", "answerable": True},

    {"id": 39, "type": "对比", "question": "年假十五天需要工作满多少年？",
     "reference": "累计工作满十年不满二十年的，年假十五天。", "answerable": True},

    {"id": 40, "type": "对比", "question": "管理序列和专业序列哪个待遇更高？",
     "reference": "两条通道职级对应、待遇相当，员工可自主选择。", "answerable": True},

    # ---------- 不可答 7 题 ----------
    {"id": 41, "type": "不可答", "question": "公司有员工食堂吗？",
     "reference": "资料中没有相关信息。", "answerable": False},

    {"id": 42, "type": "不可答", "question": "公司提供员工宿舍吗？",
     "reference": "资料中没有相关信息。", "answerable": False},

    {"id": 43, "type": "不可答", "question": "公司的股票代码是多少？",
     "reference": "资料中没有相关信息。", "answerable": False},

    {"id": 44, "type": "不可答", "question": "公司有海外分公司吗？",
     "reference": "资料中没有相关信息。", "answerable": False},

    {"id": 45, "type": "不可答", "question": "公司有心理咨询服务吗？",
     "reference": "资料中没有相关信息。", "answerable": False},

    {"id": 46, "type": "不可答", "question": "公司有托儿所吗？",
     "reference": "资料中没有相关信息。", "answerable": False},

    {"id": 47, "type": "不可答", "question": "员工申请专利有奖励吗？",
     "reference": "资料中没有相关信息。", "answerable": False},

    # ---------- 版本冲突 3 题 ----------
    {"id": 48, "type": "版本冲突", "question": "迟到累计超过几次会影响绩效？",
     "reference": "迟到累计超过十次的，当季度绩效不得评为 A 及以上（2026 修订版）。", "answerable": True},

    {"id": 49, "type": "版本冲突", "question": "二线城市的住宿标准是多少？",
     "reference": "二线城市每晚不超过四百五十元（2026 修订版）。", "answerable": True},

    {"id": 50, "type": "版本冲突", "question": "法定节假日加班是给加班费还是给调休？",
     "reference": "按三倍工资计算，不折算调休（2026 修订版）。", "answerable": True},
]

existing_ids = {c["id"] for c in cases}
for item in NEW:
    if item["id"] in existing_ids:
        raise SystemExit(f"id 冲突：{item['id']}")
    cases.append(item)

cases.sort(key=lambda c: c["id"])

with open(DST, "w", encoding="utf-8") as f:
    json.dump(cases, f, ensure_ascii=False, indent=2)

# ---------- 统计 ----------
from collections import Counter

print(f"现在共 {len(cases)} 题")
print()
print("分类：")
for t, n in sorted(Counter(c["type"] for c in cases).items()):
    print(f"  {t:5s} {n:2d} 题")
print()
print(f"可答 {sum(1 for c in cases if c['answerable'])} 题 / "
      f"不可答 {sum(1 for c in cases if not c['answerable'])} 题")
print()
print("对照表（题号 → 类型）：")
for c in cases:
    flag = "" if c["answerable"] else "  [不可答]"
    print(f"  {c['id']:2d} {c['type']:5s} {c['question']}{flag}")
