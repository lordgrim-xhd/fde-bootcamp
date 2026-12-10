# ex11.py —— 从数据库取数，复用已有的分析与报表函数
#
# 分层结构：
#   ① init_db                → 数据层：准备数据
#   ② load_students_from_db  → 数据层：读取数据
#   ③ analyze                → 业务层：计算统计
#   ④ print_report           → 显示层：输出报表
import sqlite3
from ex3 import analyze, print_report
def init_db(db_path):
    """初始化数据库：建表 + 插入示例数据。
    注意：这是【破坏性】操作，会删掉旧表。只在开发/演示时调用。
    """
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    cur.execute("DROP TABLE IF EXISTS students")
    cur.execute("""
        CREATE TABLE students (
            id    INTEGER PRIMARY KEY AUTOINCREMENT,
            name  TEXT NOT NULL,
            dept  TEXT,
            score INTEGER
        )
    """)
    cur.executemany(
        "INSERT INTO students (name, dept, score) VALUES (?, ?, ?)",
        [
            ("张三", "技术部", 88),
            ("李四", "技术部", 92),
            ("王五", "销售部", 75),
            ("赵六", "销售部", 58),
            ("钱七", "技术部", 65),
            ("孙八", "销售部", 90),
        ],
    )
    conn.commit()
    conn.close()
def load_students_from_db(db_path):
    """只读：从数据库取学生数据，返回 list of dict。
    返回的形状和 CSV / JSON 版本完全一致：
        [{"name": "张三", "score": 88}, ...]
    所以 analyze 和 print_report 不需要任何修改。
    """
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    cur.execute("SELECT name, score FROM students")
    rows = cur.fetchall()
    # Row 对象不是 dict，用列表推导式逐个转换
    students = [dict(r) for r in rows]
    conn.close()
    return students
if __name__ == "__main__":
    DB = "school.db"
    init_db(DB)                                   # ① 准备数据
    students = load_students_from_db(DB)          # ② 读取
    stats = analyze(students)                      # ③ 计算
    print_report(students, stats)        