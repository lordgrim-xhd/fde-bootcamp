"""generate_docs.py —— 批量生成测试语料

目的：把语料从 10 份扩到 30 份，做一次「检索压力测试」。

注意两点：
    1. 每份文档必须有「第X章」结构，否则切分会失效
    2. 不能提到那些「不可答题」的关键词（食堂/宿舍/班车/健身/心理咨询/托儿所/专利/股票代码/海外分公司/年会）
       否则原来的不可答题会变成可答，评测集就失效了 —— 脚本最后会自动校验

用法：python scripts/generate_docs.py
"""

import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()
client = OpenAI(
    api_key=os.environ["DEEPSEEK_API_KEY"],
    base_url="https://api.deepseek.com",
)

# 不可出现的词（否则会污染不可答题）
FORBIDDEN = ["食堂", "宿舍", "班车", "健身房", "心理咨询", "托儿所",
             "专利", "股票代码", "海外分公司", "年会"]

# (子目录, 文件名, 主题)
DOCS = [
    ("public", "预算管理制度.md", "年度预算的编制、审批、执行与调整"),
    ("public", "发票管理规范.md", "发票的开具、领取、保管与作废流程"),
    ("public", "招聘与录用管理办法.md", "招聘需求申请、面试流程、offer 审批与入职材料"),
    ("public", "实习生管理办法.md", "实习生招聘、导师分配、考核与转正"),
    ("public", "系统运维管理规范.md", "服务器巡检、变更发布、故障分级与值班"),
    ("public", "数据备份与恢复制度.md", "备份频率、保留周期、恢复演练"),
    ("public", "软件资产管理办法.md", "软件采购申请、License 管理、到期续费"),
    ("public", "固定资产盘点制度.md", "资产登记、标签、年度盘点与报废"),
    ("public", "会议管理制度.md", "会议申请、纪要、决议跟踪"),
    ("public", "招投标管理办法.md", "招标方式、评标委员会、开标流程"),
    ("public", "供应商黑名单管理规范.md", "黑名单认定标准、列入与解除流程"),
    ("public", "合同管理办法.md", "合同起草、评审、用印、归档与履约跟踪"),
    ("public", "知识产权管理办法.md", "商标、著作权、商业秘密的归属与保护"),
    ("public", "质量事故处理规程.md", "质量事故分级、上报时限、召回与整改"),
    ("public", "客户投诉处理规范.md", "投诉受理、分级响应、闭环与回访"),
    ("public", "设备维护保养制度.md", "日常点检、定期保养、备件管理"),
    ("public", "环境保护管理规定.md", "废水废气排放、危废处置、环保台账"),
    ("hr", "客户拜访管理办法.md", "拜访计划、费用标准、拜访报告"),
    ("hr", "内部讲师管理办法.md", "讲师认证、课时费、年度评优"),
    ("it", "代码规范与评审制度.md", "分支策略、代码评审、合并要求"),
]


def build_prompt(topic: str) -> str:
    banned = "、".join(FORBIDDEN)
    return f"""请写一份中国企业内部的正式管理制度文档，主题是：{topic}。

要求：
1. 用 Markdown，第一行是一级标题（# 文档名），然后分 4 个章节
2. 每个章节标题必须严格是「第一章 xxx」「第二章 xxx」「第三章 xxx」「第四章 xxx」这种格式
3. 每章 150-250 字，写具体可执行的条款，要有数字、时限、审批层级
4. 语气模仿真实企业制度文件，不要客套话，不要总结段
5. 内容必须虚构，但要在逻辑上自洽

严禁出现以下词汇（这份文档里绝对不能提到）：{banned}

只输出文档正文，不要任何解释或额外说明。"""


def main():
    out_dir = ROOT / "docs"
    created = []

    for i, (dept, filename, topic) in enumerate(DOCS, 1):
        target = out_dir / dept / filename
        if target.exists():
            print(f"[{i:2d}/{len(DOCS)}] 跳过（已存在）：{dept}/{filename}")
            continue

        print(f"[{i:2d}/{len(DOCS)}] 生成：{topic}")
        try:
            resp = client.chat.completions.create(
                model="deepseek-chat",
                temperature=0.7,
                messages=[{"role": "user", "content": build_prompt(topic)}],
            )
            text = resp.choices[0].message.content.strip()

            # 去掉可能的 ```markdown 包裹
            if text.startswith("```"):
                lines = text.split("\n")
                lines = [ln for ln in lines if not ln.strip().startswith("```")]
                text = "\n".join(lines).strip()

            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text + "\n", encoding="utf-8")
            created.append((dept, filename, len(text)))
            time.sleep(0.5)
        except Exception as e:
            print(f"    失败：{type(e).__name__}: {str(e)[:80]}")

    print()
    print(f"本次生成 {len(created)} 份文档：")
    for dept, name, size in created:
        print(f"  {dept:8s} {name:24s} {size} 字")

    # ---------- 校验：不能污染不可答题 ----------
    print()
    print("=" * 60)
    print("校验：新增文档是否提到了「不可答题」的关键词")
    print("=" * 60)

    from rag_core import load_corpus
    corpus = load_corpus("docs")
    all_text = "\n".join(c["text"] for c in corpus)

    bad = []
    for w in FORBIDDEN:
        if w in all_text:
            # 找出哪份文档提到了
            hit_sources = {c["source"] for c in corpus if w in c["text"]}
            bad.append((w, hit_sources))
            print(f"  [污染] 「{w}」出现在：{', '.join(sorted(hit_sources))}")
        else:
            print(f"  [OK]  「{w}」未出现")

    print()
    if bad:
        print(f"警告：{len(bad)} 个禁用词出现，相关评测题可能失效，需要处理。")
    else:
        print("全部通过，评测集仍然有效。")

    # ---------- 统计 ----------
    from collections import Counter
    print()
    print(f"语料现状：{len(set(c['source'] for c in corpus))} 份文档，{len(corpus)} 个块")
    for dept, n in sorted(Counter(c["dept"] for c in corpus).items()):
        print(f"  {dept:9s} {n:3d} 块")


if __name__ == "__main__":
    main()
