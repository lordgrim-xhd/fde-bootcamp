"""rag.py —— 端到端 RAG：检索 + 生成

流程：
    问题 → 向量化 → 检索 top-k 片段 → 拼进 prompt → 调大模型 → 带出处的答案
"""

import math
import os
import re

from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()

# 检索用百炼的 embedding
embed_client = OpenAI(
    api_key=os.environ["DASHSCOPE_API_KEY"],
    base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
)

# 生成用 DeepSeek 的对话模型
chat_client = OpenAI(
    api_key=os.environ["DEEPSEEK_API_KEY"],
    base_url="https://api.deepseek.com",
)

EMBED_MODEL = "qwen3.7-text-embedding"
CHAT_MODEL = "deepseek-chat"


# ============================================================
# 一、切分：按章节切
# ============================================================
def split_by_chapter(text):
    parts = re.split(r"\n(?=第[一二三四五六七八九十]+章)", text)
    return [p.strip() for p in parts if p.strip()]


# ============================================================
# 二、向量化与相似度
# ============================================================
def embed(texts):
    single = isinstance(texts, str)
    payload = [texts] if single else texts
    resp = embed_client.embeddings.create(model=EMBED_MODEL, input=payload)
    vectors = [item.embedding for item in resp.data]
    return vectors[0] if single else vectors


def cosine(v1, v2):
    dot = sum(a * b for a, b in zip(v1, v2))
    n1 = math.sqrt(sum(a * a for a in v1))
    n2 = math.sqrt(sum(b * b for b in v2))
    if n1 == 0 or n2 == 0:
        return 0.0
    return dot / (n1 * n2)


# ============================================================
# 三、检索
# ============================================================
def retrieve(question, chunks, chunk_vectors, k=2):
    q_vec = embed(question)
    scored = [
        (cosine(q_vec, vec), chunk)
        for vec, chunk in zip(chunk_vectors, chunks)
    ]
    scored.sort(key=lambda x: x[0], reverse=True)
    return scored[:k]


# ============================================================
# 四、生成：拼 prompt → 调模型
# ============================================================
PROMPT_TEMPLATE = """请【只】根据下面提供的资料回答用户问题。

资料：
{context}

用户问题：{question}

要求：
1. 只使用资料中的信息，不要编造资料里没有的内容。
2. 如果资料中没有相关信息，直接回答"资料中没有相关信息"，不要猜测。
3. 回答要简洁，控制在三句话以内。
4. 最后单独一行标注出处，格式为：出处：[资料编号]
"""


def generate(question, retrieved):
    # 把检索到的片段拼成一段文本，带编号
    context_parts = []
    for i, (score, chunk) in enumerate(retrieved, start=1):
        # 每块的第一行是章节标题，用它当出处名
        title = chunk.split("\n")[0].strip()
        context_parts.append(f"[资料{i}]（{title}）\n{chunk}")

    context = "\n\n".join(context_parts)

    prompt = PROMPT_TEMPLATE.format(context=context, question=question)

    resp = chat_client.chat.completions.create(
        model=CHAT_MODEL,
        messages=[
            {"role": "system", "content": "你是一个严谨的企业制度问答助手。"},
            {"role": "user", "content": prompt},
        ],
    )
    return resp.choices[0].message.content


# ============================================================
# 五、主流程
# ============================================================
if __name__ == "__main__":
    with open("handbook.txt", "r", encoding="utf-8") as f:
        text = f.read()

    chunks = split_by_chapter(text)
    print(f"文档切成 {len(chunks)} 块，正在向量化...")
    chunk_vectors = embed(chunks)

    questions = [
        "年假有几天？",
        "报销多久能到账？",
        "出差什么人可以坐商务舱？",
        "公司有健身房吗？",          # ← 资料里没有，测试拒答
    ]

    for q in questions:
        print("\n" + "=" * 60)
        print(f"问题：{q}")
        print("-" * 60)

        retrieved = retrieve(q, chunks, chunk_vectors, k=2)
        print("检索到：")
        for score, chunk in retrieved:
            print(f"  {score:.3f}  {chunk.split(chr(10))[0]}")

        answer = generate(q, retrieved)
        print("\n回答：")
        print(answer)
