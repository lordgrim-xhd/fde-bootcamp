"""evaluate_v4.py —— 用混合检索 + 严格 prompt 重新评测

对比 v3（纯向量 + 宽松 prompt）：
    v3 严格通过率 80%
    v4 = ?
"""

import json
import sys
import time

from rag_core import (
    chat_client,
    generate_answer,
    hybrid_retrieve,
    embed,
    split_chapters,
)

JUDGE_PROMPT = """你是一个严格的评测员。请判断【模型答案】是否与【标准答案】在事实上等价。

【问题】
{question}

【标准答案】
{reference}

【模型答案】
{answer}

判定标准：
- 等价：核心事实一致，没有矛盾，没有编造额外信息
- 部分等价：包含部分正确信息，但缺失关键点，或语气含糊
- 不等价：答错、答非所问、编造信息

请严格输出两行：
第一行只写一个词：等价 / 部分等价 / 不等价
第二行写一句话理由
"""

CHAPTER = {
    1: "请假", 2: "请假", 3: "报销", 4: "差旅", 5: "差旅", 6: "请假",
    7: "报销", 8: "差旅", 9: "考勤", 10: "请假", 11: "差旅", 12: "请假",
}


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
    alpha = float(sys.argv[2]) if len(sys.argv) > 2 else 0.5

    with open("handbook.txt", "r", encoding="utf-8") as f:
        text = f.read()
    with open(eval_file, "r", encoding="utf-8") as f:
        cases = json.load(f)

    chunks = split_chapters(text)
    print(f"评测集：{eval_file}   融合权重 alpha={alpha}（1=纯向量，0=纯BM25）")
    print(f"文档 {len(chunks)} 块，评测集 {len(cases)} 题")
    print("正在向量化文档...")
    chunk_vectors = embed(chunks)

    counts = {"等价": 0, "部分等价": 0, "不等价": 0}
    retrieval_hits = 0
    retrieval_total = 0
    total_elapsed = 0.0
    results = []

    for case in cases:
        t0 = time.time()

        hit = hybrid_retrieve(case["question"], chunks, chunk_vectors, alpha=alpha)
        answer = generate_answer(case["question"], hit["chunk"])
        verdict, reason = llm_judge(case["question"], case["reference"], answer)

        elapsed = time.time() - t0
        total_elapsed += elapsed
        counts[verdict] += 1

        exp_chapter = CHAPTER.get(case["id"])
        if exp_chapter:
            retrieval_total += 1
            retrieval_hits += exp_chapter in hit["chunk"]

        title = hit["chunk"].split(chr(10))[0].strip()
        mark = {"等价": "通过", "部分等价": "半过", "不等价": "失败"}[verdict]

        print(f"\n[{case['id']:2d}] {case['type']:4s} {case['question']}")
        print(f"   检索 融合{hit['combined']:.2f} = 向量{hit['vector']:.2f} + BM25{hit['bm25']:.1f}"
              f" | {title}")
        print(f"   答案 {answer.strip()[:75].replace(chr(10), ' ')}")
        print(f"   裁判 {mark} | {reason[:55]}")

        results.append({
            "id": case["id"],
            "question": case["question"],
            "retrieved": title,
            "combined": round(hit["combined"], 3),
            "vector": round(hit["vector"], 3),
            "bm25": round(hit["bm25"], 2),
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
    print(f"汇总（v4 混合检索 alpha={alpha}，严格 prompt）")
    print("=" * 60)
    print(f"等价 {counts['等价']} / 部分等价 {counts['部分等价']} / 不等价 {counts['不等价']}")
    print(f"严格通过率：{strict:.1f}%")
    print(f"宽松通过率：{loose:.1f}%")
    if retrieval_total:
        print(f"检索命中率：{retrieval_hits}/{retrieval_total} = {retrieval_hits / retrieval_total * 100:.1f}%")
    print(f"平均耗时：{total_elapsed / n:.2f}s/题")

    out = f"eval_results_v4_alpha{alpha}.json"
    with open(out, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
    print(f"\n结果已保存到 {out}")


if __name__ == "__main__":
    main()
