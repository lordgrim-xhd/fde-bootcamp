"""evaluate_v8.py —— 加入「版本优先」规则

v7 → v8 只改一件事：
    检索时，如果分数接近的候选里有更新的文档，优先选新的。

裁判标准与 v7 完全一致，方便对比。
"""

import json
import sys
import time

from rag_core import chat_client, embed, generate_answer, hybrid_retrieve, load_corpus

CHAPTER = {
    1: "请假", 2: "请假", 3: "报销", 4: "差旅", 5: "差旅", 6: "请假",
    7: "报销", 8: "差旅", 9: "考勤", 10: "请假", 11: "差旅", 12: "请假",
}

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

如果模型答案与标准答案描述的是不同文档的不同规定，只要核心事实一致即算等价。

请严格输出两行：
第一行只写一个词：等价 / 部分等价 / 不等价
第二行写一句话理由
"""


def llm_judge(question, reference, answer):
    resp = chat_client.chat.completions.create(
        model="deepseek-chat",
        temperature=0,
        messages=[
            {"role": "system", "content": "你是一个严格的评测员。"},
            {"role": "user", "content": JUDGE_PROMPT.format(
                question=question, reference=reference, answer=answer)},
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
    eval_file = sys.argv[1] if len(sys.argv) > 1 else "eval_set_v7.json"
    alpha = float(sys.argv[2]) if len(sys.argv) > 2 else 0.5
    tol = float(sys.argv[3]) if len(sys.argv) > 3 else 0.05

    with open(eval_file, "r", encoding="utf-8") as f:
        cases = json.load(f)

    corpus = load_corpus("docs")
    chunks = [item["text"] for item in corpus]
    years = [item["year"] for item in corpus]

    print(f"评测集：{eval_file}   alpha={alpha}   版本容差={tol}")
    print(f"语料：{len(set(i['source'] for i in corpus))} 份文档，{len(chunks)} 块")
    print(f"带年份的文件：{sorted({i['year'] for i in corpus})}")

    print("\n正在向量化...")
    chunk_vectors = embed(chunks)

    counts = {"等价": 0, "部分等价": 0, "不等价": 0}
    retrieval_hits = 0
    retrieval_total = 0
    switched = 0
    total_elapsed = 0.0
    results = []

    for case in cases:
        t0 = time.time()

        hit = hybrid_retrieve(
            case["question"], chunks, chunk_vectors,
            alpha=alpha, use_rewrite=True,
            years=years, version_tolerance=tol,
        )
        answer = generate_answer(case["question"], hit["chunk"])
        verdict, reason = llm_judge(case["question"], case["reference"], answer)

        elapsed = time.time() - t0
        total_elapsed += elapsed
        counts[verdict] += 1
        if hit["switched_by_version"]:
            switched += 1

        idx = hit["index"]
        source = corpus[idx]["source"]
        title = corpus[idx]["title"]
        year = corpus[idx]["year"]

        exp = CHAPTER.get(case["id"])
        if exp:
            retrieval_total += 1
            retrieval_hits += exp in hit["chunk"]

        mark = {"等价": "通过", "部分等价": "半过", "不等价": "失败"}[verdict]
        flag = "  [版本切换]" if hit["switched_by_version"] else ""

        print(f"\n[{case['id']:2d}] {case['type']:4s} {case['question']}")
        print(f"   检索 {hit['combined']:.2f} | {source} (year={year}) / {title}{flag}")
        print(f"   答案 {answer.strip()[:70].replace(chr(10), ' ')}")
        print(f"   裁判 {mark} | {reason[:50]}")

        results.append({
            "id": case["id"],
            "question": case["question"],
            "source": source,
            "year": year,
            "title": title,
            "switched": hit["switched_by_version"],
            "answer": answer,
            "verdict": verdict,
            "reason": reason,
            "elapsed": round(elapsed, 2),
        })
        time.sleep(0.3)

    n = len(cases)
    print("\n" + "=" * 60)
    print("汇总（v8：版本优先规则）")
    print("=" * 60)
    print(f"等价 {counts['等价']} / 部分等价 {counts['部分等价']} / 不等价 {counts['不等价']}")
    print(f"严格通过率：{counts['等价'] / n * 100:.1f}%")
    print(f"宽松通过率：{(counts['等价'] + counts['部分等价']) / n * 100:.1f}%")
    if retrieval_total:
        print(f"检索命中率：{retrieval_hits}/{retrieval_total} = {retrieval_hits / retrieval_total * 100:.1f}%")
    print(f"版本规则触发次数：{switched}")
    print(f"平均耗时：{total_elapsed / n:.2f}s/题")

    with open("eval_results_v8.json", "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
    print("\n结果已保存到 eval_results_v8.json")


if __name__ == "__main__":
    main()
