"""
Meilisearch 建库脚本
支持全量建库和增量更新两种模式。

用法:
  python indexer.py                          # 全量建库
  python indexer.py --file path/to/new.md    # 增量更新单个文件
  python indexer.py --file path/to/dir/      # 增量更新目录下所有 .md
"""
import argparse
import sys
from pathlib import Path

import meilisearch

import config
from config import (
    MEILI_URL, MEILI_API_KEY, INDEX_NAME,
    LEVEL_SUBJECT, LEVEL_GRADE, LEVEL_SOURCE,
)
from splitter import split_questions


def get_client() -> meilisearch.Client:
    """获取 Meilisearch 客户端"""
    if MEILI_API_KEY:
        return meilisearch.Client(MEILI_URL, MEILI_API_KEY)
    return meilisearch.Client(MEILI_URL)


def configure_index(index):
    """配置索引的可搜索 / 可过滤 / 可排序字段"""
    print("配置索引字段 ...")
    index.update_searchable_attributes([
        'content', 'chapter', 'source_file', 'filename'
    ])
    index.update_filterable_attributes([
        'subject', 'grade', 'source', 'type', 'filename'
    ])
    index.update_sortable_attributes(['id'])
    print("  ✓ 字段配置完成")


def extract_metadata(md_file: Path) -> dict:
    """
    从文件路径推断科目、年级、来源版本。
    路径格式: config.KNOWLEDGE_BASE_DIR / 科目 / 年级 / 来源 / xxx.md
    """
    try:
        rel = md_file.resolve().relative_to(config.KNOWLEDGE_BASE_DIR.resolve())
        parts = rel.parts  # ('数学', '小学', '人教版六年级上册', 'xxx.md')
    except ValueError:
        parts = ()

    def safe_get(idx):
        return parts[idx] if idx < len(parts) - 1 else ""  # -1 排除文件名

    return {
        "subject":  safe_get(LEVEL_SUBJECT),
        "grade":    safe_get(LEVEL_GRADE),
        "source":   safe_get(LEVEL_SOURCE),
        "filename": md_file.name,
    }


def process_file(md_file: Path, start_id: int) -> list:
    """处理单个 md 文件，返回文档列表"""
    meta = extract_metadata(md_file)
    questions = split_questions(md_file, meta.get("subject", ""))
    documents = []

    for q in questions:
        q.update({
            "id": start_id,
            **meta,
        })
        documents.append(q)
        start_id += 1

    return documents


def full_build():
    """全量建库：清空索引，遍历所有 .md 文件重建"""
    client = get_client()

    # 删除旧索引（如存在）
    try:
        client.index(INDEX_NAME).delete()
        print(f"已删除旧索引 '{INDEX_NAME}'")
    except Exception:
        pass

    # 创建新索引
    client.create_index(INDEX_NAME, {'primaryKey': 'id'})
    index = client.index(INDEX_NAME)
    configure_index(index)

    # 遍历所有 .md 文件
    md_files = sorted(config.KNOWLEDGE_BASE_DIR.rglob("*.md"))
    if not md_files:
        print(f"⚠ 未在 {config.KNOWLEDGE_BASE_DIR} 下找到任何 .md 文件")
        return

    print(f"\n找到 {len(md_files)} 个 Markdown 文件，开始切分 ...\n")

    all_docs = []
    doc_id = 0

    for md_file in md_files:
        docs = process_file(md_file, doc_id)
        print(f"  {md_file.relative_to(config.KNOWLEDGE_BASE_DIR)}  →  {len(docs)} 个单元")
        all_docs.extend(docs)
        doc_id += len(docs)

    # 批量写入（每批 1000 条）
    BATCH_SIZE = 1000
    for i in range(0, len(all_docs), BATCH_SIZE):
        batch = all_docs[i:i + BATCH_SIZE]
        task = index.add_documents(batch)
        print(f"  写入批次 {i // BATCH_SIZE + 1}（{len(batch)} 条）, taskUid={task.task_uid}")

    print(f"\n✅ 全量建库完成，共 {len(all_docs)} 个题目单元")


def incremental_update(path: str):
    """增量更新：只处理指定文件或目录"""
    p = Path(path)

    if p.is_dir():
        md_files = sorted(p.rglob("*.md"))
    elif p.is_file() and p.suffix == '.md':
        md_files = [p]
    else:
        print(f"⚠ 路径不存在或非 .md 文件: {p}")
        return

    if not md_files:
        print(f"⚠ 未找到 .md 文件: {p}")
        return

    client = get_client()
    index = client.index(INDEX_NAME)

    # 获取当前最大 ID
    try:
        stats = index.get_stats()
        max_id = stats.number_of_documents  # 近似值，足够用
    except Exception:
        max_id = 0

    print(f"增量更新，起始 ID: {max_id}\n")

    total = 0
    doc_id = max_id

    for md_file in md_files:
        docs = process_file(md_file, doc_id)
        if docs:
            task = index.add_documents(docs)
            print(f"  {md_file.name}  →  {len(docs)} 个单元, taskUid={task.task_uid}")
            total += len(docs)
            doc_id += len(docs)

    print(f"\n✅ 增量更新完成，新增 {total} 个题目单元")


def main():
    parser = argparse.ArgumentParser(
        description="Meilisearch 知识库建库工具"
    )
    parser.add_argument(
        '--file', '-f',
        help='增量更新：指定文件或目录路径'
    )
    args = parser.parse_args()

    user_input = input(f"请输入知识库根目录路径 (默认: {config.KNOWLEDGE_BASE_DIR}): ").strip()
    if user_input:
        config.KNOWLEDGE_BASE_DIR = Path(user_input)

    if args.file:
        incremental_update(args.file)
    else:
        full_build()


if __name__ == "__main__":
    main()
