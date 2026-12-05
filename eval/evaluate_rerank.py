"""evaluate_v10.py —— 两阶段检索 vs 单阶段，只比检索不比生成

关注三件事：
    1. 粗排和精排的 top-1 是否不同（rerank 改变了多少排序）
    2. 谁命中得更准
    3. 精排分能不能当"置信度"用
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

ROOT = Path(__file__).resolve().parent.parent
EVAL_SET = ROOT / "eval" / "eval_set.json"
DOCS = ROOT / "docs"
RESULTS = ROOT / "eval" / "results"

import json
import time

from rag_core import embed, load_corpus, rerank, retrieve_topk

CHAPTER = {
    1: "请假", 2: "请假", 3: "报销", 4: "差旅", 5: "差旅", 6: "请假",
    7: "报销", 8: "差旅", 9: "考勤", 10: "请假", 11: "差旅", 12: "请假",
}

# 每题应该落在哪一年的文档（2026 = 修订版，0 = 原版）
EXPECT_YEAR = {
    4: 2026, 5: 2026, 9: 2026, 11: 2026, 16: 2026, 17: 2026, 18: 2026,
    1: 0, 2: 0, 3: 0, 6: 0, 7: 0, 10: 0, 12: 0,
}


def main():
    with open(str(EVAL_SET), "r", encoding="utf-8") as f:
        cases = json.load(f)

    corpus = load_corpus(str(DOCS))
    chunks = [i["text"] for i in corpus]
    years = [i["year"] for i in corpus]

    print(f"语料 {len(chunks)} 块，评测集 {len(cases)} 题")
    print("正在向量化...")
    vectors = embed(chunks)

    same_top1 = 0
    changed = 0
    coarse_hit = 0
    rerank_hit = 0
    year_total = 0
    coarse_year_ok = 0
    rerank_year_ok = 0

    print("\n" + "=" * 70)
    rows = []

    for case in cases:
        cands, query_used = retrieve_topk(
            case["question"], chunks, vectors,
            alpha=0.5, use_rewrite=True, years=years, top_k=8,
        )
        docs = [chunks[i] for i, _ in cands]
        ranked = rerank(case["question"], docs)

        coarse_idx = cands[0][0]
        rerank_idx = cands[ranked[0]["index"]][0]

        exp = CHAPTER.get(case["id"])
        exp_year = EXPECT_YEAR.get(case["id"])

        c_title = corpus[coarse_idx]["title"]
        r_title = corpus[rerank_idx]["title"]

        ok_c = (exp in chunks[coarse_idx]) if exp else None
        ok_r = (exp in chunks[rerank_idx]) if exp else None

        if ok_c is not None:
            coarse_hit += bool(ok_c)
            rerank_hit += bool(ok_r)

        if exp_year is not None:
            year_total += 1
            coarse_year_ok += corpus[coarse_idx]["year"] == exp_year
            rerank_year_ok += corpus[rerank_idx]["year"] == exp_year

        if coarse_idx == rerank_idx:
            same_top1 += 1
        else:
            changed += 1

        flag = "" if coarse_idx == rerank_idx else "  ← 排序变了"
        print(f"\n[{case['id']:2d}] {case['question']}")
        print(f"   粗排: {corpus[coarse_idx]['source'][:14]:14s} {c_title[:16]:16s} "
              f"分{cands[0][1]:.2f}")
        print(f"   精排: {corpus[rerank_idx]['source'][:14]:14s} {r_title[:16]:16s} "
              f"分{ranked[0]['score']:.3f}{flag}")

        rows.append({
            "id": case["id"],
            "coarse_idx": coarse_idx,
            "rerank_idx": rerank_idx,
            "coarse_score": round(cands[0][1], 3),
            "rerank_score": round(ranked[0]["score"], 3),
            "same": coarse_idx == rerank_idx,
        })
        time.sleep(0.2)

    n = len(cases)
    answerable = sum(1 for c in cases if CHAPTER.get(c["id"]))

    print("\n" + "=" * 70)
    print("汇总")
    print("=" * 70)
    print(f"top-1 相同：{same_top1}/{n}")
    print(f"top-1 改变：{changed}/{n}  （rerank 推翻粗排的比例 {changed/n*100:.0f}%）")
    print()
    print(f"章节命中  粗排 {coarse_hit}/{answerable}   精排 {rerank_hit}/{answerable}")
    print(f"版本次对  粗排 {coarse_year_ok}/{year_total}   精排 {rerank_year_ok}/{year_total}")

    # 精排分能不能当置信度
    print("\n精排分分布：")
    hi = [r for r in rows if r["rerank_score"] >= 0.8]
    mid = [r for r in rows if 0.5 <= r["rerank_score"] < 0.8]
    lo = [r for r in rows if r["rerank_score"] < 0.5]
    print(f"  >= 0.8 : {len(hi)} 题 {[r['id'] for r in hi]}")
    print(f"  0.5~0.8: {len(mid)} 题 {[r['id'] for r in mid]}")
    print(f"  < 0.5  : {len(lo)} 题 {[r['id'] for r in lo]}")

    with open(str(RESULTS / "rerank_compare.json"), "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=2)
    print(f"\n结果已保存到 {RESULTS / 'rerank_compare.json'}")


if __name__ == "__main__":
    main()
