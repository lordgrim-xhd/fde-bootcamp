"""chunk_compare.py —— 定长切 vs 按结构切，比检索准确率

这是一次"迷你评测"：准备 4 个问题 + 已知正确答案，看两种切法谁命中得准。
"""

import math
import os
import re

from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()
client = OpenAI(
    api_key=os.environ["DASHSCOPE_API_KEY"],
    base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
)


def embed(texts):
    single = isinstance(texts, str)
    payload = [texts] if single else texts
    resp = client.embeddings.create(model="qwen3.7-text-embedding", input=payload)
    vectors = [item.embedding for item in resp.data]
    return vectors[0] if single else vectors


def cosine(v1, v2):
    dot = sum(a * b for a, b in zip(v1, v2))
    n1 = math.sqrt(sum(a * a for a in v1))
    n2 = math.sqrt(sum(b * b for b in v2))
    if n1 == 0 or n2 == 0:
        return 0.0
    return dot / (n1 * n2)


# ---------- 两种切法 ----------
def split_fixed(text, size=300, overlap=50):
    chunks, start = [], 0
    while start < len(text):
        chunks.append(text[start:start + size])
        start += size - overlap
    return chunks


def split_by_chapter(text):
    """按「第X章」切分，每章一块。"""
    parts = re.split(r"\n(?=第[一二三四五六七八九十]+章)", text)
    return [p.strip() for p in parts if p.strip()]


# ---------- 迷你评测集 ----------
CASES = [
    ("年假有几天", "请假"),
    ("报销多久到账", "报销"),
    ("出差住宿标准是多少", "差旅"),
    ("离职要提前多久通知", "离职"),
]


def evaluate(chunks, label):
    print(f"\n{'=' * 55}")
    print(f"{label}   共 {len(chunks)} 块")
    print("=" * 55)

    chunk_vectors = embed(chunks)
    hit = 0

    for question, keyword in CASES:
        q_vec = embed(question)
        scored = [
            (cosine(q_vec, vec), chunk)
            for vec, chunk in zip(chunk_vectors, chunks)
        ]
        scored.sort(key=lambda x: x[0], reverse=True)
        best_score, best_chunk = scored[0]

        ok = keyword in best_chunk
        hit += ok
        mark = "命中" if ok else "失败"
        print(f"\n[{mark}] {question}  (应包含「{keyword}」)")
        print(f"   分数 {best_score:.3f} | {best_chunk[:40].replace(chr(10), ' ')}...")

    print(f"\n准确率：{hit}/{len(CASES)} = {hit / len(CASES) * 100:.0f}%")
    return hit


if __name__ == "__main__":
    with open("handbook.txt", "r", encoding="utf-8") as f:
        text = f.read()

    print(f"原文 {len(text)} 字")

    fixed = split_fixed(text, size=300, overlap=50)
    chapters = split_by_chapter(text)

    a = evaluate(fixed, "【定长切】size=300 overlap=50")
    b = evaluate(chapters, "【按章节切】")
