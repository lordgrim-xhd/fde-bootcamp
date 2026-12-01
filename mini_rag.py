"""mini_rag.py —— 最小 RAG，约 30 行核心逻辑

目标：问一个问题，检索最相关的一章，让模型基于它回答。

五个 TODO，每个都很短。填完就能跑。
"""

import math
import os
import re

from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()

embed_client = OpenAI(
    api_key=os.environ["DASHSCOPE_API_KEY"],
    base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
)

chat_client = OpenAI(
    api_key=os.environ["DEEPSEEK_API_KEY"],
    base_url="https://api.deepseek.com",
)


def split_chapters(text):
    """按「第X章」把长文切成列表，每章一块。"""
    # TODO 1：用 re.split，注意要保留「第X章」这几个字
    # 提示：正则 r"\n(?=第[一二三四五六七八九十]+章)"
    pass


def embed(texts):
    """文本 → 向量。传字符串返回单个向量，传列表返回向量列表。"""
    # TODO 2：调 embed_client.embeddings.create
    # 注意：要同时支持 str 和 list 两种输入
    pass


def cosine(v1, v2):
    """余弦相似度。"""
    # TODO 3：点积 / (模长1 × 模长2)
    pass


def ask(question, chunks, chunk_vectors):
    """检索 + 生成，返回答案。"""
    q_vec = embed(question)

    # TODO 4：遍历 chunk_vectors，用 cosine 算出最像的那一块
    # 提示：可以用 max()，也可以用 sorted()
    best_chunk = None

    # TODO 5：拼 prompt 并调用 chat_client 生成答案
    # prompt 里必须包含：资料、问题、以及"资料里没有就说没有"的约束
    answer = None

    return answer


if __name__ == "__main__":
    with open("handbook.txt", "r", encoding="utf-8") as f:
        text = f.read()

    chunks = split_chapters(text)
    chunk_vectors = embed(chunks)

    question = "年假有几天？"
    print(f"问题：{question}")
    print("回答：", ask(question, chunks, chunk_vectors))
