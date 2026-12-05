"""retrieval_embed.py —— 用真 embedding 做检索，和词袋版对比

和 retrieval.py 的区别只有一个：
    向量怎么来的
        retrieval.py      → 词袋（字符二元组计数）
        retrieval_embed.py → 调百炼的 embedding 模型

余弦相似度的算法【完全一样】。
"""

import math
import os

from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()

client = OpenAI(
    api_key=os.environ["DASHSCOPE_API_KEY"],
    base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
)

DOCS = [
    "员工报销需要提交发票原件，审批流程为：直属主管、财务、财务总监。一般 5 个工作日到账。",
    "年假天数按工龄计算：满 1 年 5 天，满 5 年 10 天，满 10 年 15 天。",
    "产假为 158 天，难产增加 15 天。男方陪产假 15 天。",
    "差旅住宿标准：一线城市每晚 500 元，二线城市每晚 350 元。",
]


def embed(texts):
    """把一段或多段文本变成向量。

    传字符串 → 返回一个向量
    传列表   → 返回向量列表（一次请求搞定多条，省时间省钱）
    """
    single = isinstance(texts, str)
    payload = [texts] if single else texts

    resp = client.embeddings.create(
        model="qwen3.7-text-embedding",
        input=payload,
    )
    vectors = [item.embedding for item in resp.data]
    return vectors[0] if single else vectors


def cosine(v1, v2):
    """余弦相似度。和词袋版的公式一模一样，只是入参从 dict 变成了 list。"""
    dot = sum(a * b for a, b in zip(v1, v2))
    norm1 = math.sqrt(sum(a * a for a in v1))
    norm2 = math.sqrt(sum(b * b for b in v2))
    if norm1 == 0 or norm2 == 0:
        return 0.0
    return dot / (norm1 * norm2)


if __name__ == "__main__":
    print("正在把文档变成向量...")
    doc_vectors = embed(DOCS)
    print(f"完成：{len(DOCS)} 篇文档，每篇 {len(doc_vectors[0])} 维\n")

    queries = [
        "报销要几天到账",
        "年假有几天",
        "出差住宿能报销多少",
        "费用核销要多久",       # ← 词袋版在这里全军覆没
    ]

    for q in queries:
        q_vec = embed(q)

        scored = []
        for vec, doc in zip(doc_vectors, DOCS):
            scored.append((cosine(q_vec, vec), doc))
        scored.sort(key=lambda x: x[0], reverse=True)

        print(f"问题：{q}")
        for score, doc in scored[:2]:
            print(f"  {score:.3f}  {doc[:30]}...")
        print()
