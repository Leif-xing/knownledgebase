"""
本地知识库系统 — 集中配置
"""
from pathlib import Path

# ── Meilisearch ──────────────────────────────────────────────
MEILI_URL = "http://127.0.0.1:7700"
MEILI_API_KEY = ""          # 如设置了 master key 请填写
INDEX_NAME = "knowledge_base"

# ── 知识库根目录 ─────────────────────────────────────────────
KNOWLEDGE_BASE_DIR = Path("E:/knownledge")

# ── 切分策略配置 ─────────────────────────────────────────────
# 根据科目的不同，选取不同的切分方案和边界参数
SPLIT_CONFIG = {
    "数学": {
        "chunk_size": 800,
        "chunk_overlap": 150,
        "use_regex": True,     # 理科结构严谨，优先保留原来的题号正则切分以保证一题一块
        "context_chars": 1000, # 理科注重局部推导，短上下文即可
    },
    "物理": {
        "chunk_size": 800,
        "chunk_overlap": 150,
        "use_regex": True,
        "context_chars": 1000,
    },
    "化学": {
        "chunk_size": 800,
        "chunk_overlap": 150,
        "use_regex": True,
        "context_chars": 1000,
    },
    "语文": {
        "chunk_size": 1000,
        "chunk_overlap": 200,
        "use_regex": False,    # 语文大段阅读多，题目杂，采用纯滑动窗口切分
        "context_chars": 3000, # 文科阅读量大，需要足够长上下文防断章取义
    },
    "英语": {
        "chunk_size": 1000,
        "chunk_overlap": 200,
        "use_regex": False,
        "context_chars": 2000,
    },
    "default": {
        "chunk_size": 800,
        "chunk_overlap": 150,
        "use_regex": False,
        "context_chars": 1500,
    }
}

# ── 上下文截取 ───────────────────────────────────────────────
CONTEXT_CHARS = 2000        # auto 模式下截取命中位置前后各多少字符
FILE_SIZE_THRESHOLD_KB = 50 # 全文传递 / 截取的分界阈值（KB）

# ── 目录层级映射（相对于 KNOWLEDGE_BASE_DIR） ────────────────
# 例: D:/knowledge_base/数学/小学/人教版六年级上册/xxx.md
#              subject ──┘   └── grade  └── source
# 以下数字表示相对于 KNOWLEDGE_BASE_DIR 的子目录层级（0-indexed）
LEVEL_SUBJECT = 0   # 第 1 层 = 科目
LEVEL_GRADE   = 1   # 第 2 层 = 年级
LEVEL_SOURCE  = 2   # 第 3 层 = 版本/来源

# ── MCP 服务 ─────────────────────────────────────────────────
MCP_HOST = "0.0.0.0"
MCP_PORT = 8000
