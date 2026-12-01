"""evaluate_v3.py —— 用 LLM 当裁判（LLM-as-a-Judge）

和 v2 的区别：
    v2：关键词命中 → 通过（会放过"打太极"的答案）
    v3：把【标准答案】和【模型答案】一起给裁判模型，让它判定等价性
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


RAG_PROMPT = """请只根据下面的资料回答问题。

资料：
{chunk}

问题：{question}

要求：
1. 只使用资料中的信息，不要编造。
2. 资料里没有答案，就直接回答"资料中没有相关信息"。
3. 回答不超过三句话。
"""

JUDGE_PROMPT = """你是一个严格的评测员。请判断【模型答案】是否与【标准答案】在事实上等价。

【问题】
{question}

【标准答案】
{reference}

【模型答案】
{answer}

判定标准：
- 等价：核心事实一致，没有矛盾，没有编造额外信息
- 部分等价：包含部分正确信息，但缺失关键点，或语气含糊（例如反复说"无法确定"却没有给出确定结论）
- 不等价：答错、答非所问、编造信息

请严格输出两行：
第一行只写一个词：等价 / 部分等价 / 不等价
第二行写一句话理由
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


def llm_judge(question, reference, answer):
    resp = chat_client.chat.completions.create(
        model="deepseek-chat",
        temperature=0,
        messages=[
            {"role": "system", "content": "你是一个严格的评测员。"},
            {
                "role": "user",
                "content": JUDGE_PROMPT.format(
                    question=question, reference=reference, answer=answer
                ),
            },
        ],
    )
    text = resp.choices[0].message.content.strip()

    verdict, reason = "不等价", ""
    for line in text.split("\n"):
        line = line.strip()
        if not line:
            continue
        if line in ("等价", "部分等价", "不等价"):
            verdict = line
        elif not reason:
            reason = line
    return verdict, reason


def main():
    eval_file = sys.argv[1] if len(sys.argv) > 1 else "eval_set_v3.json"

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
    counts = {"等价": 0, "部分等价": 0, "不等价": 0}
    retrieval_hits = 0
    total_elapsed = 0.0

    for case in cases:
        t0 = time.time()

        q_vec = embed(case["question"])
        scored = [
            (cosine(q_vec, vec), chunk)
            for vec, chunk in zip(chunk_vectors, chunks)
        ]
        score, chunk = max(scored, key=lambda x: x[0])

        answer = generate_answer(case["question"], chunk)
        verdict, reason = llm_judge(case["question"], case["reference"], answer)

        elapsed = time.time() - t0
        total_elapsed += elapsed

        counts[verdict] += 1
        if case.get("chapter") and case["chapter"] in chunk:
            retrieval_hits += 1

        chapter_title = chunk.split(chr(10))[0].strip()

        mark = {"等价": "通过", "部分等价": "半过", "不等价": "失败"}[verdict]
        print(f"\n[{case['id']:2d}/{len(cases)}] {case['type']:4s} {case['question']}")
        print(f"   检索 {score:.3f} | {chapter_title}")
        print(f"   答案 {answer.strip()[:80].replace(chr(10), ' ')}")
        print(f"   裁判 {mark}（{verdict}）| {reason[:60]}")
        print(f"   耗时 {elapsed:.1f}s")

        results.append({
            "id": case["id"],
            "type": case["type"],
            "question": case["question"],
            "retrieved": chapter_title,
            "retrieval_score": round(score, 3),
            "answer": answer,
            "verdict": verdict,
            "reason": reason,
            "elapsed": round(elapsed, 2),
        })

        time.sleep(0.3)

    n = len(cases)
    strict = counts["等价"] / n * 100
    loose = (counts["等价"] + counts["部分等价"]) / n * 100

    print("\n" + "=" * 60)
    print("汇总（LLM 裁判）")
    print("=" * 60)
    print(f"等价    {counts['等价']:2d}/{n}")
    print(f"部分等价 {counts['部分等价']:2d}/{n}")
    print(f"不等价   {counts['不等价']:2d}/{n}")
    print(f"\n严格通过率（只算等价）：{strict:.1f}%")
    print(f"宽松通过率（含部分等价）：{loose:.1f}%")
    print(f"检索命中率：{retrieval_hits}/{n} = {retrieval_hits / n * 100:.1f}%")
    print(f"平均耗时：{total_elapsed / n:.2f}s/题")

    with open("eval_results_v3.json", "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
    print("\n结果已保存到 eval_results_v3.json")


if __name__ == "__main__":
    main()
