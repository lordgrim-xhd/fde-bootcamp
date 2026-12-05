"""evaluate_rag.py —— 跑评测集，出指标报告

三层判定：
  1. 检索命中：top-1 章节对不对
  2. 答案判定：关键词覆盖（自动）+ 标记待复核
  3. 拒答判定：不可答题有没有正确拒答
"""

import json
import math
import os
import re
import sys
import time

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

REFUSAL_MARKERS = ["没有相关信息", "未提及", "资料中没有", "没有提到", "无法回答"]


def split_chapters(text):
    parts = re.split(r"\n(?=第[一二三四五六七八九十]+章)", text)
    return [p.strip() for p in parts if p.strip()]


def embed(texts):
    single = isinstance(texts, str)
    payload = [texts] if single else texts
    resp = embed_client.embeddings.create(
        model="qwen3.7-text-embedding", input=payload
    )
    vectors = [item.embedding for item in resp.data]
    return vectors[0] if single else vectors


def cosine(v1, v2):
    dot = sum(a * b for a, b in zip(v1, v2))
    n1 = math.sqrt(sum(a * a for a in v1))
    n2 = math.sqrt(sum(b * b for b in v2))
    if n1 == 0 or n2 == 0:
        return 0.0
    return dot / (n1 * n2)


def retrieve_one(question, chunks, chunk_vectors):
    q_vec = embed(question)
    scored = [
        (cosine(q_vec, vec), chunk)
        for vec, chunk in zip(chunk_vectors, chunks)
    ]
    return max(scored, key=lambda x: x[0])


PROMPT = """请只根据下面的资料回答问题。

资料：
{chunk}

问题：{question}

要求：
1. 只使用资料中的信息，不要编造。
2. 资料里没有答案，就直接回答"资料中没有相关信息"。
3. 回答不超过三句话。
"""


def generate(question, chunk):
    resp = chat_client.chat.completions.create(
        model="deepseek-chat",
        messages=[
            {"role": "system", "content": "你是一个严谨的企业制度问答助手。"},
            {"role": "user", "content": PROMPT.format(chunk=chunk, question=question)},
        ],
    )
    return resp.choices[0].message.content


def judge(case, chunk, answer):
    """返回 (检索命中, 答案判定, 说明)"""
    # ① 检索命中
    if case["answerable"]:
        retrieval_ok = case["chapter"] in chunk
    else:
        retrieval_ok = None      # 不可答题不判检索

    # ② 答案判定
    if case["answerable"]:
        hit_kw = [k for k in case["keywords"] if k in answer]
        answer_ok = len(hit_kw) > 0
        note = f"命中关键词：{hit_kw}" if hit_kw else "未命中任何关键词"
    else:
        refused = any(m in answer for m in REFUSAL_MARKERS)
        answer_ok = refused
        note = "正确拒答" if refused else "★ 可能编造了"

    return retrieval_ok, answer_ok, note


def main():
    # 支持命令行指定评测集：python evaluate_rag.py eval_set_v2.json
    eval_file = sys.argv[1] if len(sys.argv) > 1 else "eval_set.json"

    with open("handbook.txt", "r", encoding="utf-8") as f:
        text = f.read()
    with open(eval_file, "r", encoding="utf-8") as f:
        cases = json.load(f)

    chunks = split_chapters(text)
    print(f"评测集：{eval_file}")
    print(f"文档 {len(chunks)} 块，评测集 {len(cases)} 题")
    print("正在向量化文档...")
    chunk_vectors = embed(chunks)

    results = []
    retrieval_hits = 0
    retrieval_total = 0
    answer_hits = 0
    refusal_hits = 0
    refusal_total = 0
    total_elapsed = 0.0

    for case in cases:
        t0 = time.time()

        score, chunk = retrieve_one(case["question"], chunks, chunk_vectors)
        answer = generate(case["question"], chunk)

        elapsed = time.time() - t0
        total_elapsed += elapsed

        retrieval_ok, answer_ok, note = judge(case, chunk, answer)

        if retrieval_ok is not None:
            retrieval_total += 1
            retrieval_hits += bool(retrieval_ok)

        if case["answerable"]:
            answer_hits += bool(answer_ok)
        else:
            refusal_total += 1
            refusal_hits += bool(answer_ok)

        chapter_title = chunk.split(chr(10))[0].strip()

        print(f"\n[{case['id']:2d}/{len(cases)}] {case['type']:4s} {case['question']}")
        print(f"   检索 {score:.3f} | {chapter_title}"
              + (" ✓" if retrieval_ok else (" ✗" if retrieval_ok is False else "")))
        print(f"   答案 {answer.strip()[:70].replace(chr(10), ' ')}")
        print(f"   判定 {'通过' if answer_ok else '失败'} | {note} | {elapsed:.1f}s")

        results.append({
            "id": case["id"],
            "type": case["type"],
            "question": case["question"],
            "retrieval_score": round(score, 3),
            "retrieved_chapter": chapter_title,
            "retrieval_ok": retrieval_ok,
            "answer": answer,
            "answer_ok": answer_ok,
            "note": note,
            "elapsed": round(elapsed, 2),
        })

        time.sleep(0.3)      # 避免触发限流

    answerable_total = sum(1 for c in cases if c["answerable"])

    print("\n" + "=" * 60)
    print("汇总")
    print("=" * 60)
    print(f"检索命中率：{retrieval_hits}/{retrieval_total} = {retrieval_hits / retrieval_total * 100:.1f}%")
    print(f"答案正确率：{answer_hits}/{answerable_total} = {answer_hits / answerable_total * 100:.1f}%")
    print(f"拒答准确率：{refusal_hits}/{refusal_total} = {refusal_hits / refusal_total * 100:.1f}%")
    print(f"平均耗时：  {total_elapsed / len(cases):.2f}s/题")

    with open("eval_results.json", "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
    print("\n结果已保存到 eval_results.json")


if __name__ == "__main__":
    main()
