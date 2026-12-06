"""index_store.py —— 向量索引的持久化与增量更新

要解决的问题：
    现在的做法是"每次启动，把所有文档重新读一遍、重新向量化一遍"。
    加一份文档，就要等 8 秒，还得重启服务。

现在的做法：
    把切分结果和向量存进 SQLite。启动时比对文件指纹，
    只重算【新增】和【改动】的文件，【没变】的直接从库里读。

两张表：
    files  (path, hash)                     —— 记每个文件的指纹
    chunks (source, dept, title, year,      —— 记每块的内容和向量
            text, vector)

文件指纹用 sha256(内容)。内容和上次一样 → 跳过。
"""

import hashlib
import json
import sqlite3
from pathlib import Path

from rag_core import READERS, embed, split_chapters


def file_hash(path: Path) -> str:
    """对文件内容做 sha256。不用 mtime，因为改回原内容时指纹应当一致。"""
    h = hashlib.sha256()
    h.update(path.read_bytes())
    return h.hexdigest()


class VectorIndex:
    def __init__(self, db_path="index.db", docs_folder="docs", min_length=20):
        self.db_path = str(db_path)
        self.docs_folder = Path(docs_folder)
        self.min_length = min_length
        self._init_db()

    # ---------- 建表 ----------
    def _init_db(self):
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS files (
                    path TEXT PRIMARY KEY,
                    hash TEXT NOT NULL
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS chunks (
                    id     INTEGER PRIMARY KEY AUTOINCREMENT,
                    source TEXT NOT NULL,
                    dept   TEXT NOT NULL,
                    title  TEXT,
                    year   INTEGER DEFAULT 0,
                    text   TEXT NOT NULL,
                    vector TEXT NOT NULL
                )
            """)
            conn.execute("CREATE INDEX IF NOT EXISTS idx_chunks_source ON chunks(source)")

    # ---------- 查询现有指纹 ----------
    def _known_hashes(self) -> dict[str, str]:
        with sqlite3.connect(self.db_path) as conn:
            rows = conn.execute("SELECT path, hash FROM files").fetchall()
        return {r[0]: r[1] for r in rows}

    # ---------- 扫描磁盘 ----------
    def _scan_files(self) -> dict[str, Path]:
        found = {}
        for p in sorted(self.docs_folder.rglob("*")):
            if p.is_file() and p.suffix.lower() in READERS:
                # 用相对路径做 key，换机器也能对应
                found[str(p.relative_to(self.docs_folder))] = p
        return found

    # ---------- 解析一个文件 → 块列表 ----------
    def _parse(self, path: Path) -> list[dict]:
        rel = str(path.relative_to(self.docs_folder))
        dept = path.parent.name
        text = READERS[path.suffix.lower()](path)

        import re
        m = re.search(r"(20\d{2})", path.stem)
        year = int(m.group(1)) if m else 0

        out = []
        for ch in split_chapters(text):
            if len(ch) < self.min_length:
                continue
            lines = [ln.strip() for ln in ch.split("\n") if ln.strip()]
            out.append({
                "source": path.name,
                "dept": dept,
                "title": lines[0] if lines else "",
                "year": year,
                "text": ch,
            })
        return out

    # ---------- 核心：增量同步 ----------
    def sync(self) -> dict:
        """比对磁盘与索引，只处理变化的文件。返回统计。"""
        on_disk = self._scan_files()
        known = self._known_hashes()

        added, updated, removed, unchanged = [], [], [], []
        to_process = []          # [(path, rel, hash)]

        for rel, path in on_disk.items():
            h = file_hash(path)
            if rel not in known:
                added.append(rel)
                to_process.append((path, rel, h))
            elif known[rel] != h:
                updated.append(rel)
                to_process.append((path, rel, h))
            else:
                unchanged.append(rel)

        for rel in known:
            if rel not in on_disk:
                removed.append(rel)

        # 处理新增/改动：先删旧块，再写新块
        if to_process:
            with sqlite3.connect(self.db_path) as conn:
                for path, rel, h in to_process:
                    conn.execute("DELETE FROM chunks WHERE source = ?", (path.name,))

                    blocks = self._parse(path)
                    if blocks:
                        vectors = embed([b["text"] for b in blocks])
                        conn.executemany(
                            "INSERT INTO chunks (source, dept, title, year, text, vector) "
                            "VALUES (?, ?, ?, ?, ?, ?)",
                            [
                                (b["source"], b["dept"], b["title"], b["year"],
                                 b["text"], json.dumps(v))
                                for b, v in zip(blocks, vectors)
                            ],
                        )
                    conn.execute(
                        "INSERT OR REPLACE INTO files (path, hash) VALUES (?, ?)",
                        (rel, h),
                    )
                conn.commit()

        # 处理删除
        if removed:
            with sqlite3.connect(self.db_path) as conn:
                for rel in removed:
                    name = Path(rel).name
                    conn.execute("DELETE FROM chunks WHERE source = ?", (name,))
                    conn.execute("DELETE FROM files WHERE path = ?", (rel,))
                conn.commit()

        return {
            "added": added,
            "updated": updated,
            "removed": removed,
            "unchanged": unchanged,
            "embedded": len(to_process),
        }

    # ---------- 读出全部 ----------
    def load_all(self) -> tuple[list[dict], list[list[float]]]:
        with sqlite3.connect(self.db_path) as conn:
            rows = conn.execute(
                "SELECT source, dept, title, year, text, vector FROM chunks ORDER BY id"
            ).fetchall()

        corpus, vectors = [], []
        for source, dept, title, year, text, vec in rows:
            corpus.append({
                "source": source, "dept": dept, "title": title,
                "year": year, "text": text,
            })
            vectors.append(json.loads(vec))
        return corpus, vectors

    # ---------- 统计 ----------
    def stats(self) -> dict:
        with sqlite3.connect(self.db_path) as conn:
            n_files = conn.execute("SELECT COUNT(*) FROM files").fetchone()[0]
            n_chunks = conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
            depts = conn.execute(
                "SELECT dept, COUNT(*) FROM chunks GROUP BY dept ORDER BY dept"
            ).fetchall()
        return {"files": n_files, "chunks": n_chunks, "by_dept": depts}
