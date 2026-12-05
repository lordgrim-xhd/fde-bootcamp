"""evaluate_v11.py —— 置信度门控

思路：rerank 分低于阈值就直接拒答，不调生成模型。

对比两种情况：
    无门控：所有题都调生成模型
    有门控：分数低的直接拒答（省一次 API 调用）

关注指标：
    拒答正确率   —— 不可答题里，正确拒答的比例
    误拒率       —— 可答题里，被门控错误拒掉的比例
    平均耗时     —— 应该下降
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

ROOT = Path(__file__).resolve().parent.parent
EVAL_SET = ROOT / "eval" / "eval_set.json"
DOCS = ROOT / "docs"
RESULTS = ROOT / "eval" / "results"

import json
import sys
import time

from rag_core import (
    embed,
    generate_answer,
    load_corpus,
    two_stage_retrieve,
)

REFUSAL = "资料中没有相关信息。"
THRESHOLD = 0.5
VOTES = 3


def judge_once(question, reference, context, answer):
    from rag_core import chat_client

    prompt = f"""你是一个严格的评测员。请判断【模型答案】是否正确回答了问题。

【问题】
{question}

【原文资料】
{context}

【参考要点】（只是要点，不要求穷尽）
{reference}

【模型答案】
{answer}

判定标准：
- 等价：核心事实与原文一致，回答了问题，没有编造原文中不存在的信息。
- 部分等价：包含部分正确信息，但缺失关键点，或语气含糊。
- 不等价：答错、答非所问、编造原文中不存在的信息。

请严格输出两行：
第一行只写一个词：等价 / 部分等价 / 不等价
第二行写一句话理由
"""
    resp = chat_client.chat.completions.create(
        model="deepseek-chat",
        temperature=0,
        messages=[
            {"role": "system", "content": "你是一个严格的评测员。"},
            {"role": "user", "content": prompt},
        ],
    )
    for line in resp.choices[0].message.content.strip().split("\n"):
        line = line.strip()
        if line in ("等价", "部分等价", "不等价"):
            return line
    return "不等价"


def judge_majority(question, reference, context, answer, votes=VOTES):
    vs = [judge_once(question, reference, context, answer) for _ in range(votes)]
    from collections import Counter
    c = Counter(vs)
    top = max(c.values())
    tied = [v for v, n in c.items() if n == top]
    order = {"不等价": 0, "部分等价": 1, "等价": 2}
    return (tied[0] if len(tied) == 1 else min(tied, key=lambda v: order[v])), vs


def main():
    threshold = float(sys.argv[1]) if len(sys.argv) > 1 else THRESHOLD

    with open(str(EVAL_SET), "r", encoding="utf-8") as f:
        cases = json.load(f)

    corpus = load_corpus(str(DOCS))
    chunks = [i["text"] for i in corpus]
    years = [i["year"] for i in corpus]

    print(f"阈值 {threshold}   每题裁判 {VOTES} 次取多数")
    print("正在向量化...")
    vectors = embed(chunks)

    counts = {"等价": 0, "部分等价": 0, "不等价": 0}
    gated_refuse = 0
    false_refuse = 0
    answerable_total = 0
    unanswerable_total = 0
    refuse_ok = 0
    total_elapsed = 0.0
    results = []

    for case in cases:
        t0 = time.time()

        r = two_stage_retrieve(
            case["question"], chunks, vectors,
            alpha=0.5, use_rewrite=True, years=years, top_k=8,
        )
        score = r["rerank_score"]

        if score < threshold:
            answer = REFUSAL
            gated = True
            gated_refuse += 1
        else:
            answer = generate_answer(case["question"], r["chunk"])
            gated = False

        verdict, votes = judge_majority(
            case["question"], case["reference"], r["chunk"], answer
        )
        elapsed = time.time() - t0
        total_elapsed += elapsed
        counts[verdict] += 1

        if case["answerable"]:
            answerable_total += 1
            if gated:
                false_refuse += 1
        else:
            unanswerable_total += 1
            if gated:
                refuse_ok += 1

        tag = "门控拒答" if gated else "正常生成"
        idx = r["index"]
        print(f"\n[{case['id']:2d}] {case['question']}")
        print(f"   精排 {score:.3f} → {tag}")
        print(f"   命中 {corpus[idx]['source']} / {corpus[idx]['title']}")
        print(f"   答案 {answer.strip()[:70]}")
        print(f"   裁判 {verdict}  {votes}  {elapsed:.2f}s")

        results.append({
            "id": case["id"],
            "question": case["question"],
            "rerank_score": round(score, 3),
            "gated": gated,
            "answerable": case["answerable"],
            "answer": answer,
            "verdict": verdict,
            "elapsed": round(elapsed, 2),
        })
        time.sleep(0.2)

    n = len(cases)
    print("\n" + "=" * 60)
    print(f"汇总（阈值 {threshold}）")
    print("=" * 60)
    print(f"等价 {counts['等价']} / 半过 {counts['部分等价']} / 不等价 {counts['不等价']}")
    print(f"严格通过率：{counts['等价'] / n * 100:.1f}%")
    print(f"宽松通过率：{(counts['等价'] + counts['部分等价']) / n * 100:.1f}%")
    print()
    print(f"门控拒答：{gated_refuse} 题")
    print(f"  不可答题被门控拦住：{refuse_ok}/{unanswerable_total}")
    print(f"  可答题被误拒：{false_refuse}/{answerable_total}  ← 这个必须为 0")
    print(f"平均耗时：{total_elapsed / n:.2f}s/题")

    with open(str(RESULTS / "gating.json"), "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
    print(f"\n结果已保存到 {RESULTS / 'gating.json'}")


if __name__ == "__main__":
    main()
