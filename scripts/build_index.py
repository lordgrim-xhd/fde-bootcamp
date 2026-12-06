"""build_index.py —— 构建 / 更新向量索引（增量）

用法：
    python scripts/build_index.py

第一次运行：把所有文档向量化并写入 index.db
之后再运行：只处理新增和改动的文件，没变的一律跳过
"""

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from index_store import VectorIndex

idx = VectorIndex(db_path=ROOT / "index.db", docs_folder=ROOT / "docs")

print("正在同步索引...")
t0 = time.time()
result = idx.sync()
elapsed = time.time() - t0

print(f"耗时 {elapsed:.2f}s")
print()
print(f"  新增 {len(result['added'])} 个文件")
for f in result["added"]:
    print(f"    + {f}")
print(f"  改动 {len(result['updated'])} 个文件")
for f in result["updated"]:
    print(f"    ~ {f}")
print(f"  删除 {len(result['removed'])} 个文件")
for f in result["removed"]:
    print(f"    - {f}")
print(f"  未变 {len(result['unchanged'])} 个文件（跳过）")
print()
print(f"  本次实际向量化 {result['embedded']} 个文件")

s = idx.stats()
print()
print(f"索引现状：{s['files']} 个文件，{s['chunks']} 个块")
for dept, n in s["by_dept"]:
    print(f"    {dept:9s} {n:2d} 块")
