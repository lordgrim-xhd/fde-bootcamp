"""evaluate_v9.py —— 可复现的评测

和 v8 的区别：
    1. 每题判 3 次，取多数（多数投票抵消裁判随机性）
    2. 跑 N 轮，报告 min / max / 平均，而不是单点数字

用法：
    python evaluate_v9.py eval_set_v7.json 2 3
                                           ↑ ↑
                                        轮数 每轮裁判次数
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
from collections import Counter

from rag_core import chat_client, embed, generate_answer, hybrid_retrieve, load_corpus

CHAPTER = {
    1: "请假", 2: "请假", 3: "报销", 4: "差旅", 5: "差旅", 6: "请假",
    7: "报销", 8: "差旅", 9: "考勤", 10: "请假", 11: "差旅", 12: "请假",
}

JUDGE_PROMPT = """你是一个严格的评测员。请判断【模型答案】是否正确回答了问题。

【问题】
{question}

【原文资料】（模型能看到的就是这些）
{context}

【参考要点】（只是要点，不要求穷尽）
{reference}

【模型答案】
{answer}

判定标准：
- 等价：核心事实与【原文资料】一致，回答了问题，没有编造原文中不存在的信息。
  如果模型答案补充了【原文资料】中确实存在的细节，即使【参考要点】没写，仍算等价。
- 部分等价：包含部分正确信息，但缺失关键点，或语气含糊、不给出结论。
- 不等价：答错、答非所问、编造了【原文资料】中不存在的信息。

请严格输出两行：
第一行只写一个词：等价 / 部分等价 / 不等价
第二行写一句话理由
"""

VERDICT_ORDER = {"不等价": 0, "部分等价": 1, "等价": 2}


def judge_once(question, reference, context, answer):
    resp = chat_client.chat.completions.create(
        model="deepseek-chat",
        temperature=0,
        messages=[
            {"role": "system", "content": "你是一个严格的评测员。"},
            {"role": "user", "content": JUDGE_PROMPT.format(
                question=question, reference=reference,
                context=context, answer=answer)},
        ],
    )
    text = resp.choices[0].message.content.strip()

    for line in text.split("\n"):
        line = line.strip()
        if line in VERDICT_ORDER:
            return line
    return "不等价"


def judge_majority(question, reference, context, answer, votes=3):
    """判 votes 次，取多数。平票时取更保守的那个（不虚高分数）。"""
    verdicts = [judge_once(question, reference, context, answer) for _ in range(votes)]

    counts = Counter(verdicts)
    top_count = max(counts.values())
    tied = [v for v, n in counts.items() if n == top_count]

    if len(tied) == 1:
        return tied[0], verdicts
    # 平票：取最保守（等级最低）的
    return min(tied, key=lambda v: VERDICT_ORDER[v]), verdicts


def run_round(cases, corpus, chunks, vectors, years, votes):
    """跑一轮完整评测，返回本题判定列表。"""
    rows = []
    for case in cases:
        hit = hybrid_retrieve(
            case["question"], chunks, vectors,
            alpha=0.5, use_rewrite=True,
            years=years, version_tolerance=0.05,
        )
        answer = generate_answer(case["question"], hit["chunk"])
        verdict, raw = judge_majority(
            case["question"], case["reference"], hit["chunk"], answer, votes=votes
        )
        rows.append({
            "id": case["id"],
            "answer": answer,
            "verdict": verdict,
            "raw_votes": raw,
        })
        time.sleep(0.2)
    return rows


def summarize(rows):
    n = len(rows)
    eq = sum(1 for r in rows if r["verdict"] == "等价")
    pe = sum(1 for r in rows if r["verdict"] == "部分等价")
    ne = sum(1 for r in rows if r["verdict"] == "不等价")
    return {
        "等价": eq, "部分等价": pe, "不等价": ne,
        "严格": eq / n * 100,
        "宽松": (eq + pe) / n * 100,
    }


def main():
    eval_file = sys.argv[1] if len(sys.argv) > 1 else str(EVAL_SET)
    rounds = int(sys.argv[2]) if len(sys.argv) > 2 else 2
    votes = int(sys.argv[3]) if len(sys.argv) > 3 else 3

    with open(eval_file, "r", encoding="utf-8") as f:
        cases = json.load(f)

    corpus = load_corpus(str(DOCS))
    chunks = [i["text"] for i in corpus]
    years = [i["year"] for i in corpus]

    print(f"评测集：{eval_file}")
    print(f"跑 {rounds} 轮，每题裁判 {votes} 次取多数")
    print(f"语料：{len(chunks)} 块")
    print("正在向量化...")
    vectors = embed(chunks)

    results = []
    for r in range(1, rounds + 1):
        print(f"\n{'=' * 55}")
        print(f"第 {r} 轮")
        print("=" * 55)

        rows = run_round(cases, corpus, chunks, vectors, years, votes)
        s = summarize(rows)
        results.append(rows)

        print(f"  等价 {s['等价']} / 半过 {s['部分等价']} / 不等价 {s['不等价']}")
        print(f"  严格 {s['严格']:.1f}%   宽松 {s['宽松']:.1f}%")

        # 有分歧的题（3 次判定不一样）
        for row in rows:
            if len(set(row["raw_votes"])) > 1:
                print(f"  [分歧] 第{row['id']}题 {row['raw_votes']} → 取 {row['verdict']}")

    # ===== 汇总：区间 =====
    print("\n" + "=" * 55)
    print("汇总：区间报告")
    print("=" * 55)

    strict = [summarize(r)["严格"] for r in results]
    loose = [summarize(r)["宽松"] for r in results]

    print(f"严格通过率：{[f'{x:.1f}%' for x in strict]}")
    print(f"  区间 {min(strict):.1f}% ~ {max(strict):.1f}%   平均 {sum(strict)/len(strict):.1f}%")
    print(f"宽松通过率：{[f'{x:.1f}%' for x in loose]}")
    print(f"  区间 {min(loose):.1f}% ~ {max(loose):.1f}%   平均 {sum(loose)/len(loose):.1f}%")
    print(f"严格指标波动：{max(strict)-min(strict):.1f} 个点")
    print(f"宽松指标波动：{max(loose)-min(loose):.1f} 个点")

    with open(str(RESULTS / "reproducible.json"), "w", encoding="utf-8") as f:
        json.dump({
            "rounds": results,
            "strict_range": [min(strict), max(strict)],
            "loose_range": [min(loose), max(loose)],
        }, f, ensure_ascii=False, indent=2)
    print(f"\n结果已保存到 {RESULTS / 'reproducible.json'}")


if __name__ == "__main__":
    main()
