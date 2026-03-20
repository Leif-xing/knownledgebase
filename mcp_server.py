"""
MCP 工具服务
提供 search_knowledge 和 get_context 两个工具供 Cherry Studio 调用。

启动方式:
  python mcp_server.py              # SSE 模式（默认，Cherry Studio 推荐）
  python mcp_server.py --stdio      # stdio 模式
"""
import argparse
from pathlib import Path
from typing import Optional

import meilisearch
from mcp.server.fastmcp import FastMCP

from config import (
    MEILI_URL, MEILI_API_KEY, INDEX_NAME,
    CONTEXT_CHARS, FILE_SIZE_THRESHOLD_KB,
    MCP_HOST, MCP_PORT,
)

# ── 创建 MCP 服务实例 ────────────────────────────────────────
mcp = FastMCP("知识库检索工具")


def _get_index():
    """获取 Meilisearch 索引"""
    if MEILI_API_KEY:
        client = meilisearch.Client(MEILI_URL, MEILI_API_KEY)
    else:
        client = meilisearch.Client(MEILI_URL)
    return client.index(INDEX_NAME)


# ── 工具 1：search_knowledge ─────────────────────────────────
@mcp.tool()
def search_knowledge(
    query: str,
    subject: Optional[str] = None,
    grade: Optional[str] = None,
    source: Optional[str] = None,
    mode: str = "phrase",
    limit: int = 5,
) -> list:
    """
    在知识库中搜索题目或知识点。

    参数：
    - query:   搜索关键词。phrase 模式下多个短语用中文顿号分隔，如 "一万年前、青藏高原"
    - subject: 科目过滤，如 "数学"、"物理"、"化学"
    - grade:   年级过滤，如 "小学"、"初中"
    - source:  来源版本过滤，如 "人教版六年级上册"
    - mode:    搜索模式
               - phrase: 短语精确匹配（默认），多词用顿号分隔
               - all:    所有词必须出现，顺序不限
               - fuzzy:  模糊搜索
    - limit:   返回结果数量上限，默认 5

    返回命中题目列表，每条包含高亮内容、来源文件、行号、图片等信息。
    """
    index = _get_index()

    # 根据模式构造查询
    if mode == "phrase":
        # 用顿号或逗号分隔的多个短语 → 每个加引号
        separators = ['、', '，', ',']
        terms = [query]
        for sep in separators:
            new_terms = []
            for t in terms:
                new_terms.extend(t.split(sep))
            terms = new_terms
        terms = [t.strip() for t in terms if t.strip()]
        q = " ".join([f'"{t}"' for t in terms])
        strategy = "all"
    elif mode == "all":
        q = query
        strategy = "all"
    else:  # fuzzy
        q = query
        strategy = "last"

    # 构造过滤条件
    filters = []
    if subject:
        filters.append(f'subject = "{subject}"')
    if grade:
        filters.append(f'grade = "{grade}"')
    if source:
        filters.append(f'source = "{source}"')

    # 执行搜索
    search_params = {
        'matchingStrategy': strategy,
        'attributesToCrop': ['content'],
        'cropLength': 200,
        'attributesToHighlight': ['content'],
        'highlightPreTag': '【',
        'highlightPostTag': '】',
        'limit': limit,
    }
    if filters:
        search_params['filter'] = ' AND '.join(filters)

    result = index.search(q, search_params)

    import re
    # 整理返回结果
    hits = []
    for hit in result.get('hits', []):
        # 优先使用 Meilisearch 返回的高亮且已被智能 Crop (截取匹配范围) 的字段
        snippet = hit.get('_formatted', {}).get('content', '')
        if not snippet:
            snippet = hit.get('content', '')
            
        # 增加长度安全截断
        if len(snippet) > 1500:
            snippet = snippet[:1500] + "\n...(内容已截断)"
            
        # 【关键修复】动态从当前真实要发给大模型的文本片段中提取图片
        # 这样确保大模型看到的文本里有几张图片，我们就传几张图片，解决对应不上的问题。
        actual_images = re.findall(r'!\[.*?\]\((images/[^)]+)\)', snippet)
        
        # 针对长切块，用户反馈往往只有第一张是高度相关的，其余可能是并列的其它题目。
        # 这里限制最多只取前 2 张图片发送，防止无关图片干扰模型视野。
        actual_images = actual_images[:2]

        hits.append({
            "content_snippet": snippet,
            "source_file": hit.get('source_file', ''),
            "filename": hit.get('filename', ''),
            "line_start": hit.get('line_start'),
            "line_end": hit.get('line_end'),
            "chapter": hit.get('chapter', ''),
            "subject": hit.get('subject', ''),
            "grade": hit.get('grade', ''),
            "source": hit.get('source', ''),
            "images": actual_images,
        })

    import json
    from mcp.server.fastmcp import Image

    result_dict = {
        "query": query,
        "mode": mode,
        "total_hits": result.get('estimatedTotalHits', 0),
        "hits": hits,
    }
    
    results = [json.dumps(result_dict, ensure_ascii=False, indent=2)]
    
    # 提取本次命中的所有图片路径
    img_paths = set()
    for hit in hits:
        for img in hit.get("images", []):
            base_dir = Path(hit["source_file"]).parent
            img_path = base_dir / img
            if img_path.exists():
                img_paths.add(str(img_path.resolve()))
                
    for img_path in img_paths:
        try:
            results.append(Image(path=img_path))
        except Exception:
            pass

    return results


# ── 工具 2：get_context ──────────────────────────────────────
@mcp.tool()
def get_context(
    file_path: str,
    line_start: Optional[int] = None,
    line_end: Optional[int] = None,
    mode: str = "auto",
    context_chars: Optional[int] = None,
) -> list:
    """
    获取知识库文件的上下文内容。通常在 search_knowledge 命中后调用，
    将原文内容注入大模型上下文以辅助回答。

    参数：
    - file_path:     文件绝对路径（来自 search_knowledge 返回的 source_file）
    - line_start:    题目起始行号（来自 search_knowledge 返回值）
    - line_end:      题目结束行号（来自 search_knowledge 返回值）
    - mode:          上下文传递策略
                     - auto（默认）: 文件 < 50KB 传全文，否则取自动科目定长的字符上下文
                     - full: 始终传完整文件
                     - question: 只传命中题目本身
    - context_chars: 指定截取的前后字符数，若不传则根据科目自动决定（理科短，文科长）

    返回包含文件内容、元信息和相关文本段的列表。
    """
    from config import KNOWLEDGE_BASE_DIR, SPLIT_CONFIG
    path = Path(file_path)

    if not path.exists():
        return [{"error": f"文件不存在: {file_path}"}]

    # 根据科目自动推断 context_chars（理科少些，文科多些）
    if context_chars is None:
        try:
            rel_path = path.relative_to(KNOWLEDGE_BASE_DIR)
            subject = rel_path.parts[0] if len(rel_path.parts) > 0 else "default"
        except ValueError:
            subject = "default"
        context_chars = SPLIT_CONFIG.get(subject, SPLIT_CONFIG.get("default", {})).get("context_chars", CONTEXT_CHARS)

    content = path.read_text(encoding="utf-8")
    size_kb = path.stat().st_size / 1024
    lines = content.split('\n')

    # 提取被命中的题目内容
    question_text = ""
    if line_start is not None and line_end is not None:
        line_start = max(0, line_start)
        line_end = min(len(lines) - 1, line_end)
        question_text = '\n'.join(lines[line_start:line_end + 1])

    # 根据模式决定返回内容
    if mode == "full":
        result_content = content
    elif mode == "question":
        result_content = question_text if question_text else content
    else:  # auto
        if size_kb < FILE_SIZE_THRESHOLD_KB:
            result_content = content
        else:
            if question_text:
                mid_pos = content.find(question_text)
                if mid_pos >= 0:
                    start = max(0, mid_pos - context_chars)
                    end = min(len(content), mid_pos + len(question_text) + context_chars)
                    result_content = content[start:end]
                else:
                    result_content = question_text
            else:
                result_content = content

    import json

    result_dict = {
        "file_path": file_path,
        "file_size_kb": round(size_kb, 1),
        "mode_used": mode if mode != "auto" else (
            "full_file" if size_kb < FILE_SIZE_THRESHOLD_KB else "context_window"
        ),
        "content": result_content,
        "content_length": len(result_content),
        # 不再传递图片，只返回文本上下文（解决大模型请求图片过多报错及减少传输负担）
    }

    results = [json.dumps(result_dict, ensure_ascii=False, indent=2)]
    return results


# ── 启动入口 ─────────────────────────────────────────────────
def main():
    import uvicorn
    import os
    
    # 猴子补丁：修复 Windows 下 Uvicorn 使用 SSE 时 Ctrl+C 无法退出的 Bug
    original_handle_exit = getattr(uvicorn.Server, "handle_exit", None)
    def patched_handle_exit(self, sig, frame):
        print("\n\n[通知] 收到退出信号，正在强制结束服务...")
        os._exit(0)
    if original_handle_exit:
        uvicorn.Server.handle_exit = patched_handle_exit

    parser = argparse.ArgumentParser(description="知识库 MCP 工具服务")
    parser.add_argument(
        '--stdio', action='store_true',
        help='使用 stdio 传输模式（默认使用 SSE）'
    )
    parser.add_argument(
        '--port', type=int, default=MCP_PORT,
        help=f'SSE 模式监听端口（默认 {MCP_PORT}）'
    )
    args = parser.parse_args()

    if args.stdio:
        print("以 stdio 模式启动 MCP 服务 ...")
        mcp.run(transport="stdio")
    else:
        print(f"以 SSE 模式启动 MCP 服务: http://{MCP_HOST}:{args.port}/sse")
        mcp.settings.host = MCP_HOST
        mcp.settings.port = args.port
        mcp.run(transport="sse")


if __name__ == "__main__":
    main()
