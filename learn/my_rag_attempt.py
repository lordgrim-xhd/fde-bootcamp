"""my_rag_attempt.py —— 你手写的那版 RAG，修好后的样子

每一处改动都用【修 N】标出，编号对应下面这份清单：
    1  全角逗号 → 英文逗号
    2  embeddings.creat → create
    3  n2 用了 v1 → 应该用 v2（静默 bug，最危险）
    4  consine → cosine
    5  列表推导式缺右括号
    6  sort/return 被放进列表里 → 移到外面
    7  context_part → context_parts
    8  chat .completions.creat → chat.completions.create
    9  {content} 与 context= 不对应 → 统一成 {context}
    10 chunk → chunks
    11 __main_ → __main__
    12 if __name__ 块被写进 generate 内部 → 移到最外层
    13 for 循环体没有缩进
    14 只更具 → 只根据（拼写）

运行：python learn/my_rag_attempt.py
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

EMBED_MODEL = "qwen3.7-text-embedding"
CHAT_MODEL = "deepseek-chat"


def split_by_chapter(text):
    # 【修 1】原来的逗号是全角「，」，Python 不认，必须是英文「,」
    parts = re.split(r"\n(?=第[一二三四五六七八九十]+章)", text)
    return [p.strip() for p in parts if p.strip()]


def embed(texts, batch_size=10):
    """文本 → 向量。自动分批，避免超过接口单次上限。

    【修 15】原版是把所有块一次性传给接口，块数一多就报错：
              batch size is invalid, it should not be larger than 20
             百炼 embedding 接口单次最多 20 条，这里取 10 作为安全值。
    """
    single = isinstance(texts, str)
    payload = [texts] if single else texts

    all_vectors = []
    for i in range(0, len(payload), batch_size):
        batch = payload[i:i + batch_size]

        # 【修 2】creat → create（少了个 e）
        resp = embed_client.embeddings.create(model=EMBED_MODEL, input=batch)

        # 按 index 排序，保证返回顺序和输入一致
        ordered = sorted(resp.data, key=lambda d: d.index)
        all_vectors.extend(item.embedding for item in ordered)

    return all_vectors[0] if single else all_vectors


def cosine(v1, v2):
    dot = sum(a * b for a, b in zip(v1, v2))
    n1 = math.sqrt(sum(a * a for a in v1))

    # 【修 3】原来写的是 `for a in v1`，算成了 v1 自己的长度
    # 后果：cosine(A,B) 永远等于 1.0，检索彻底失效，而且不报错
    n2 = math.sqrt(sum(b * b for b in v2))

    if n1 == 0 or n2 == 0:
        return 0.0
    return dot / (n1 * n2)


def retrieve(question, chunks, chunk_vectors, k=2):
    q_vec = embed(question)

    # 【修 4】consine → cosine
    # 【修 5】原来的列表推导式少了右括号「]」
    scored = [
        (cosine(q_vec, vec), chunk)
        for vec, chunk in zip(chunk_vectors, chunks)
    ]

    # 【修 6】原来 sort 和 return 被写进了列表推导式内部（缩进错位）
    scored.sort(key=lambda x: x[0], reverse=True)
    return scored[:k]


# 【修 9】prompt 里花括号的名字必须和 .format() 传的键一致
# 原来模板写 {content}，但调用时传的是 context=...，会报 KeyError
# 【修 14】「只更具」→「只根据」
PROMPT_TEMPLATE = """请只根据下面的资料回答用户问题。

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
    context_parts = []
    for i, (score, chunk) in enumerate(retrieved, start=1):
        title = chunk.split("\n")[0].strip()
        # 【修 7】context_part → context_parts（漏了 s，变量名对不上）
        context_parts.append(f"[资料{i}]（{title}）\n{chunk}")

    context = "\n\n".join(context_parts)
    prompt = PROMPT_TEMPLATE.format(context=context, question=question)

    # 【修 8】chat .completions.creat → chat.completions.create
    #         （多了个空格，且 create 拼错）
    resp = chat_client.chat.completions.create(
        model=CHAT_MODEL,
        messages=[
            {"role": "system", "content": "你是一个严谨的企业制度问答助手。"},
            {"role": "user", "content": prompt},
        ],
    )
    return resp.choices[0].message.content


# 【修 12】原来这个 if 块缩进在 generate 函数内部，永远不会执行
#         它必须放在最外层（缩进 0）
if __name__ == "__main__":          # 【修 11】_main_ → __main__
    from pathlib import Path

    # 语料从单个 handbook.txt 换成了 docs/ 目录（原来的文件已归档到 archive/）
    docs_dir = Path(__file__).resolve().parent.parent / "docs"
    texts = []
    for p in sorted(docs_dir.rglob("*.md")):
        texts.append(p.read_text(encoding="utf-8"))
    text = "\n".join(texts)

    chunks = split_by_chapter(text)
    print(f"文档切成 {len(chunks)} 块，正在向量化...")   # 【修 10】chunk → chunks

    chunk_vectors = embed(chunks)

    questions = [
        "年假有几天？",
        "报销多久能到账？",
        "公司有健身房吗？",
    ]

    for q in questions:
        # 【修 13】原来这一行后面的语句没有缩进，循环体是空的
        print()
        print("=" * 60)
        print(f"问题：{q}")

        retrieved = retrieve(q, chunks, chunk_vectors, k=2)
        for score, chunk in retrieved:
            title = chunk.split("\n")[0].strip()
            print(f"  {score:.3f}  {title}")

        print()
        print("回答：", generate(q, retrieved).strip())
