"""rag_core.py —— RAG 核心模块（可复用）

把切分、检索、生成都收在这里，评测脚本只调用，不重复实现。

v4 相比 v3 改了两处：
  1. 混合检索：向量相似度 + BM25（关键词），按权重融合
  2. 更严格的 prompt：禁止引入资料之外的知识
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


# ============================================================
# 切分
# ============================================================
def split_chapters(text):
    parts = re.split(r"\n(?=第[一二三四五六七八九十]+章)", text)
    return [p.strip() for p in parts if p.strip()]


# ============================================================
# 语料加载：读取目录下所有 .md，按章节切成带来源的块
# ============================================================
def load_corpus(folder="docs"):
    """返回 [{"source": 文件名, "title": 章节标题, "text": 块内容, "year": 版本年份}, ...]

    year 从文件名里的四位年份提取（如「2026修订」→ 2026）。
    没写年份的视为最旧（0），因为修订版一般都会在文件名里标年份。
    """
    from pathlib import Path

    items = []
    for path in sorted(Path(folder).glob("*.md")):
        text = path.read_text(encoding="utf-8")
        m = re.search(r"(20\d{2})", path.stem)
        year = int(m.group(1)) if m else 0

        for ch in split_chapters(text):
            lines = [ln.strip() for ln in ch.split("\n") if ln.strip()]
            items.append({
                "source": path.name,
                "title": lines[0] if lines else "",
                "text": ch,
                "year": year,
            })
    return items


# ============================================================
# 向量化与余弦
# ============================================================
def embed(texts, batch_size=10):
    """文本 → 向量。自动分批，避免超过接口的单次上限。

    百炼 embedding 接口单次最多 20 条，这里取 10 作为安全值。
    """
    single = isinstance(texts, str)
    payload = [texts] if single else texts

    all_vectors = []
    for i in range(0, len(payload), batch_size):
        batch = payload[i:i + batch_size]
        resp = embed_client.embeddings.create(
            model="qwen3.7-text-embedding", input=batch
        )
        # 按 index 排序，保证返回顺序和输入一致
        ordered = sorted(resp.data, key=lambda d: d.index)
        all_vectors.extend(item.embedding for item in ordered)

    return all_vectors[0] if single else all_vectors


def cosine(v1, v2):
    dot = sum(a * b for a, b in zip(v1, v2))
    n1 = math.sqrt(sum(a * a for a in v1))
    n2 = math.sqrt(sum(b * b for b in v2))
    if n1 == 0 or n2 == 0:
        return 0.0
    return dot / (n1 * n2)


# ============================================================
# BM25：关键词检索
# ============================================================
def tokenize(text):
    """字符二元组。够用，且零依赖。"""
    clean = "".join(ch for ch in text if ch.strip())
    return [clean[i:i + 2] for i in range(len(clean) - 1)]


def bm25_scores(query, docs, k1=1.5, b=0.75):
    """BM25 打分。核心思想：稀有词权重高，文档越长越吃亏。"""
    q_terms = tokenize(query)
    doc_terms = [tokenize(d) for d in docs]
    n_docs = len(docs)
    avg_len = sum(len(t) for t in doc_terms) / n_docs

    # IDF：一个词在越少文档里出现，它越"有区分度"，权重越高
    idf = {}
    for term in set(q_terms):
        df = sum(1 for t in doc_terms if term in t)
        idf[term] = math.log((n_docs - df + 0.5) / (df + 0.5) + 1)

    scores = []
    for terms in doc_terms:
        dl = len(terms)
        s = 0.0
        for term in q_terms:
            f = terms.count(term)          # 该词在这篇文档里出现几次
            if f == 0:
                continue
            s += idf[term] * (f * (k1 + 1)) / (
                f + k1 * (1 - b + b * dl / avg_len)
            )
        scores.append(s)
    return scores


def _normalize(scores):
    """把分数拉到 0~1，方便和另一种检索结果融合。"""
    lo, hi = min(scores), max(scores)
    if hi == lo:
        return [0.0] * len(scores)
    return [(s - lo) / (hi - lo) for s in scores]


# ============================================================
# 查询改写：把用户口语改写成"文档里的说法"
# ============================================================
REWRITE_PROMPT = """把用户的口语问题改写成适合检索的关键词短语。

规则：
1. 保留核心意图，用正式的说法（像是制度文件里会出现的词）
2. 不要回答问题，只输出改写后的一行
3. 不要加引号、解释或前缀

示例：
用户问题：我下个月结婚能休几天？
改写：婚假 天数

用户问题：{question}
改写："""


def rewrite_query(question):
    """返回改写后的检索用短语。失败则退回原问题。"""
    try:
        resp = chat_client.chat.completions.create(
            model="deepseek-chat",
            temperature=0,
            messages=[{"role": "user", "content": REWRITE_PROMPT.format(question=question)}],
        )
        text = resp.choices[0].message.content.strip()
        text = text.removeprefix("改写：").strip()
        return text or question
    except Exception:
        return question


# ============================================================
# 混合检索
# ============================================================
def hybrid_retrieve(question, chunks, chunk_vectors, alpha=0.5, use_rewrite=False,
                    years=None, version_tolerance=0.05):
    """向量检索和 BM25 各算一遍，加权融合后取最优。

    alpha=1.0 → 纯向量；alpha=0.0 → 纯 BM25。
    use_rewrite=True → 先用 LLM 把口语改写成关键词再检索。
    years          → 每个块的来源年份；传入后启用「版本优先」规则
    version_tolerance → 分数差距在这个范围内，视为「并列」，取更新的
    """
    search_query = rewrite_query(question) if use_rewrite else question
    q_vec = embed(search_query)

    vec_scores = [cosine(q_vec, v) for v in chunk_vectors]
    bm_scores = bm25_scores(search_query, chunks)

    vec_n = _normalize(vec_scores)
    bm_n = _normalize(bm_scores)

    combined = [
        alpha * v + (1 - alpha) * b
        for v, b in zip(vec_n, bm_n)
    ]

    best = max(range(len(chunks)), key=lambda i: combined[i])
    best_index = best

    # ---- 版本优先规则 ----
    # 如果分数接近的候选里有更新的文档，就换用它
    if years:
        top_score = combined[best]
        close = [
            i for i in range(len(chunks))
            if combined[i] >= top_score - version_tolerance
        ]
        # 在这些"并列"的候选里，取年份最大的；年份相同则取分数最高的
        best_index = max(close, key=lambda i: (years[i], combined[i]))

    return {
        "index": best_index,
        "chunk": chunks[best_index],
        "combined": combined[best_index],
        "vector": vec_scores[best_index],
        "bm25": bm_scores[best_index],
        "query_used": search_query,
        "switched_by_version": best_index != best,
    }


# ============================================================
# 生成
# ============================================================
RAG_PROMPT = """请只根据下面的资料回答问题。

资料：
{chunk}

问题：{question}

要求：
1. 只使用资料中的信息，不要编造。
2. 资料里没有答案，就直接回答"资料中没有相关信息"。
3. 不要引入资料之外的知识，包括常识。如果资料没有明确说明，就指出"资料未明确说明"。
4. 回答不超过三句话。
"""


def generate_answer(question, chunk):
    resp = chat_client.chat.completions.create(
        model="deepseek-chat",
        messages=[
            {"role": "system", "content": "你是一个严谨的企业制度问答助手。"},
            {"role": "user", "content": RAG_PROMPT.format(chunk=chunk, question=question)},
        ],
    )
    return resp.choices[0].message.content
