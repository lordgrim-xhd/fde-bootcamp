"""extract.py —— 结构化输出演示：从自然语言里抽取报销信息

对比三种做法：
    ① 自由文本        → 程序没法直接用
    ② prompt 要 JSON  → 能用，但偶尔带 markdown 代码块
    ③ JSON 模式 + 校验 → 稳定，且能发现"信息不全"

运行：python extract.py
"""

import json
import os
from datetime import date

from dotenv import load_dotenv
from openai import OpenAI
from pydantic import BaseModel, Field, ValidationError
from typing import Literal, Optional

load_dotenv()

client = OpenAI(
    api_key=os.environ["DEEPSEEK_API_KEY"],
    base_url="https://api.deepseek.com",
)

MODEL = "deepseek-chat"
TODAY = date.today().isoformat()          # 模型不知道今天几号，我们告诉它


# ============================================================
# 一、定义"我要什么"：用 Pydantic 描述数据结构
# ============================================================
class Expense(BaseModel):
    """一张报销单的结构。所有字段都可能缺失——因为用户经常说不清。"""

    amount: Optional[float] = Field(None, description="金额，单位元，只填数字")
    date: Optional[str] = Field(None, description="发生日期，格式 YYYY-MM-DD")
    category: Optional[Literal["差旅", "餐饮", "办公", "交通", "其他"]] = Field(
        None, description="费用类别，只能从给定选项里选"
    )
    city: Optional[str] = Field(None, description="发生城市")
    note: Optional[str] = Field(None, description="哪些字段无法确定，以及原因")
    confidence: Literal["high", "medium", "low"] = Field(
        "low", description="整体抽取置信度"
    )


# ============================================================
# 二、三种做法
# ============================================================
def free_text(text):
    """① 自由文本：让模型随便说"""
    resp = client.chat.completions.create(
        model=MODEL,
        temperature=0,
        messages=[
            {"role": "system", "content": "你是一个报销单信息提取助手。"},
            {"role": "user", "content": f"从下面这段话里提取报销信息：\n{text}"},
        ],
    )
    return resp.choices[0].message.content


def prompt_json(text):
    """② 只在 prompt 里要求 JSON"""
    schema = json.dumps(Expense.model_json_schema(), ensure_ascii=False)
    resp = client.chat.completions.create(
        model=MODEL,
        temperature=0,
        messages=[
            {"role": "system", "content": "你是一个报销单信息提取助手，只输出 JSON。"},
            {"role": "user", "content":
                f"按这个 JSON Schema 提取信息：\n{schema}\n\n文本：\n{text}"},
        ],
    )
    return resp.choices[0].message.content


def structured(text):
    """③ JSON 模式 + Pydantic 校验"""
    schema = json.dumps(Expense.model_json_schema(), ensure_ascii=False)
    resp = client.chat.completions.create(
        model=MODEL,
        temperature=0,
        response_format={"type": "json_object"},     # ← 强制输出 JSON
        messages=[
            {"role": "system",
             "content": f"你是一个报销单信息提取助手，只输出 JSON 对象。今天是 {TODAY}。"},
            {"role": "user", "content":
                f"按这个 JSON Schema 提取信息。不确定的字段填 null，"
                f"并在 note 里说明原因。"
                f"文本里没写年份时，按今天（{TODAY}）推断最近的合理日期。\n\n"
                f"Schema：\n{schema}\n\n文本：\n{text}"},
        ],
    )
    raw = resp.choices[0].message.content
    data = json.loads(raw)              # 解析
    return Expense.model_validate(data)  # 校验


# ============================================================
# 三、测试
# ============================================================
CASES = [
    "11月28日我在上海出差，住宿花了856.5元，发票已经开好了，申请报销。",
    "上周打车去客户那边，大概一百多块钱吧，需要报销一下。",
    "你好，请问报销流程是什么？",
]

if __name__ == "__main__":
    for i, text in enumerate(CASES, 1):
        print("=" * 62)
        print(f"用例 {i}：{text}")
        print("=" * 62)

        print("\n【① 自由文本】")
        print(free_text(text).strip())

        print("\n【③ JSON 模式 + 校验】")
        try:
            e = structured(text)
            print(json.dumps(e.model_dump(), ensure_ascii=False, indent=2))
        except (json.JSONDecodeError, ValidationError) as exc:
            print(f"  解析/校验失败：{type(exc).__name__}: {str(exc)[:120]}")

        print()
