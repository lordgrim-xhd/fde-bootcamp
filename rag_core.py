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
def read_markdown(path):
    """读 .md：直接读文本。"""
    return path.read_text(encoding="utf-8")


def read_docx(path):
    """读 .docx：把段落和表格都抽成文本。

    Word 里的标题（Heading 1/2）也是段落，所以「第X章」会被原样读出来，
    后面按章节切分时能正常工作。
    """
    from docx import Document

    doc = Document(str(path))
    lines = []

    for p in doc.paragraphs:
        t = p.text.strip()
        if t:
            lines.append(t)

    # 表格单独处理：每行拼成「a | b | c」
    for table in doc.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells]
            if any(cells):
                lines.append(" | ".join(cells))

    return "\n".join(lines)


# 扩展名 → 读取函数。加新格式只需在这里加一行。
READERS = {
    ".md": read_markdown,
    ".txt": read_markdown,
    ".docx": read_docx,
}


# ============================================================
# 权限：角色 → 可见的部门目录
# ============================================================
ROLE_ACCESS = {
    "employee": {"public"},                      # 普通员工：只有全员制度
    "hr":       {"public", "hr"},                # HR：加上人力制度
    "finance":  {"public", "finance"},           # 财务：加上财务制度
    "it":       {"public", "it"},                # IT：加上信息安全制度
    "admin":    {"public", "hr", "finance", "it"},  # 管理员：全部
}


def allowed_indices(corpus, role):
    """返回该角色有权访问的块下标集合。"""
    depts = ROLE_ACCESS.get(role)
    if depts is None:
        return set()                             # 未知角色 = 什么都看不到
    return {i for i, item in enumerate(corpus) if item["dept"] in depts}


def load_corpus(folder="docs", min_length=20):
    """返回 [{"source": 文件名, "title": 章节标题, "text": 块内容,
             "year": 版本年份, "dept": 所属部门}, ...]

    目录即权限：docs/public/、docs/hr/、docs/finance/、docs/it/
    year 从文件名里的四位年份提取（如「2026修订」→ 2026），没写视为最旧（0）。
    min_length：过滤掉过短的块（例如只有一行标题、没有正文的块）。
    """
    from pathlib import Path

    items = []
    skipped = 0

    for path in sorted(Path(folder).rglob("*")):
        if not path.is_file():
            continue

        reader = READERS.get(path.suffix.lower())
        if reader is None:
            continue                      # 不认识的格式，跳过

        dept = path.parent.name           # public / hr / finance / it
        text = reader(path)
        m = re.search(r"(20\d{2})", path.stem)
        year = int(m.group(1)) if m else 0

        for ch in split_chapters(text):
            lines = [ln.strip() for ln in ch.split("\n") if ln.strip()]
            if len(ch) < min_length:
                skipped += 1
                continue

            items.append({
                "source": path.name,
                "title": lines[0] if lines else "",
                "text": ch,
                "year": year,
                "dept": dept,
            })

    if skipped:
        print(f"[load_corpus] 跳过了 {skipped} 个过短的块（< {min_length} 字）")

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
# 精排（rerank）：用专门的模型重新给「问题-文档」打分
# ============================================================
RERANK_URL = "https://dashscope.aliyuncs.com/api/v1/services/rerank/text-rerank/text-rerank"
RERANK_MODEL = "qwen3.7-text-rerank"


def rerank(query, documents, top_n=None):
    """对候选文档重新打分。返回 [{"index": 本地下标, "score": 相关性}, ...]，按分数降序。"""
    import json as _json
    import urllib.request

    body = {
        "model": RERANK_MODEL,
        "input": {"query": query, "documents": documents},
        "parameters": {"top_n": top_n or len(documents), "return_documents": False},
    }
    req = urllib.request.Request(
        RERANK_URL,
        data=_json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {os.environ['DASHSCOPE_API_KEY']}",
            "Content-Type": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = _json.loads(resp.read().decode("utf-8"))

    results = [
        {"index": r["index"], "score": r["relevance_score"]}
        for r in data["output"]["results"]
    ]
    results.sort(key=lambda x: x["score"], reverse=True)
    return results


# ============================================================
# 粗排：返回 top-k 候选
# ============================================================
def retrieve_topk(question, chunks, chunk_vectors, alpha=0.5, use_rewrite=False,
                  years=None, version_tolerance=0.05, debug=False,top_k=8, allowed=None):
    """混合检索，返回 [(全局下标, 分数), ...]，按分数降序。

    allowed：允许访问的块下标集合（权限过滤）。None 表示不限。
             注意是【在算分前就排除】，不是算完再删——否则不可见的块会干扰排序。
    """
    if allowed is not None and not allowed:
        return [], question                       # 一个块都看不到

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

    # 权限过滤：不可见的块直接打成负无穷，永远排不进候选
    if allowed is not None:
        combined = [
            c if i in allowed else float("-inf")
            for i, c in enumerate(combined)
        ]

    order = sorted(range(len(chunks)), key=lambda i: combined[i], reverse=True)
    top = order[:top_k]

    # 版本优先规则：最高分附近若有更新版本，移到第一位
    if years and top:
        top_score = combined[top[0]]
        close = [i for i in top if combined[i] >= top_score - version_tolerance]
        best = max(close, key=lambda i: (years[i], combined[i]))
        top = [best] + [i for i in top if i != best]
    
    if debug:
        print(f"[debug] 候选前 {len(top)} 名：")
        for rank, i in enumerate(top, start=1):
            preview = chunks[i][:20].replace("\n", " ")
            print(f"  {rank}. {combined[i]:.4f}  {preview}...")

    return [(i, combined[i]) for i in top], search_query


# ============================================================
# 两阶段检索：粗排取 top_k，精排取第 1
# ============================================================
def two_stage_retrieve(question, chunks, chunk_vectors, alpha=0.5,
                       use_rewrite=True, years=None, top_k=8,
                       version_tolerance=0.1, allowed=None):
    candidates, search_query = retrieve_topk(
        question, chunks, chunk_vectors,
        alpha=alpha, use_rewrite=use_rewrite,
        years=None, top_k=top_k,          # 粗排阶段不应用版本规则
        allowed=allowed,
    )

    # 没有任何可见文档：直接返回，调用方应当拒答
    if not candidates:
        return {
            "index": None, "chunk": None, "reason": "no_visible_docs",
            "coarse": None, "rerank_score": 0.0,
            "query_used": search_query, "n_candidates": 0,
            "switched_by_version": False,
        }

    docs = [chunks[i] for i, _ in candidates]
    ranked = rerank(question, docs)       # 用原始问题打分（rerank 认自然问法）

    best_local = ranked[0]["index"]

    # 版本规则放在 rerank 之后：精排分接近时，优先更新的文档
    if years:
        top_score = ranked[0]["score"]
        close = [r for r in ranked if r["score"] >= top_score - version_tolerance]
        best_local = max(
            close,
            key=lambda r: (years[candidates[r["index"]][0]], r["score"]),
        )["index"]

    global_idx, coarse = candidates[best_local]

    return {
        "index": global_idx,
        "chunk": chunks[global_idx],
        "coarse": coarse,
        "rerank_score": next(r["score"] for r in ranked if r["index"] == best_local),
        "query_used": search_query,
        "n_candidates": len(candidates),
        "switched_by_version": best_local != ranked[0]["index"],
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
        temperature=0,                 # 评测必须可复现：固定温度，避免每次答案不同
        messages=[
            {"role": "system", "content": "你是一个严谨的企业制度问答助手。"},
            {"role": "user", "content": RAG_PROMPT.format(chunk=chunk, question=question)},
        ],
    )
    return resp.choices[0].message.content


def generate_answer_stream(question, chunk):
    """流式生成：逐块 yield 文本片段。

    API 返回的不是完整答案，而是一串 chunk，每个 chunk 带一小段增量文本
    （delta = 增量）。
    """
    stream = chat_client.chat.completions.create(
        model="deepseek-chat",
        temperature=0,                 # 和普通接口保持一致
        messages=[
            {"role": "system", "content": "你是一个严谨的企业制度问答助手。"},
            {"role": "user", "content": RAG_PROMPT.format(chunk=chunk, question=question)},
        ],
        stream=True,
    )

    for chunk_obj in stream:
        delta = chunk_obj.choices[0].delta.content
        if delta:                      # 有些 chunk 的 content 是 None
            yield delta
