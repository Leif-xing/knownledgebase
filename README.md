# 本地知识库检索与对话系统

基于 MinerU 处理过的中小学理科教材/试卷/作业 Markdown 文件，构建 **Meilisearch 全文索引 + MCP 工具**，接入 Cherry Studio 实现"一句话提问 → 自动检索知识库 → 大模型回答"的完整链路。

## 架构概览

```
MinerU 处理输出 (.md + images/)
        ↓
   ┌──────────┐
   │ indexer  │ ← 一次性建库 / 增量更新
   └────┬─────┘
        ↓
  ┌───────────┐
  │Meilisearch│ ← 全文索引，毫秒级检索
  └─────┬─────┘
        ↓
  ┌───────────┐
  │MCP Server │ ← search_knowledge + get_context
  └─────┬─────┘
        ↓
  ┌──────────────┐
  │Cherry Studio │ ← MCP 工具自动注入上下文，大模型回答
  └──────────────┘
```

---

## 1. 环境准备

### 1.1 安装 Python 依赖

```bash
pip install -r requirements.txt
```

### 1.2 下载并启动 Meilisearch

从 [Meilisearch Releases](https://github.com/meilisearch/meilisearch/releases) 下载 Windows 可执行文件，命令行运行：

```bash
meilisearch.exe --http-addr 127.0.0.1:7700
```

浏览器打开 `http://127.0.0.1:7700` 确认运行成功。

---

## 2. 准备知识库目录

MinerU 处理输出的文件按以下结构组织（**目录层级即分类依据**）：

```
D:\knowledge_base\
├── 数学\                    ← 科目 (subject)
│   ├── 小学\                ← 年级 (grade)
│   │   ├── 人教版六年级上册\ ← 来源 (source)
│   │   │   ├── xxx.md
│   │   │   └── images\
│   │   └── 人教版六年级下册\
│   └── 初中\
├── 物理\
├── 化学\
└── 试卷\
    └── 2024期中\
```

> **注意**：默认知识库路径为 `D:\knowledge_base`，如需修改请编辑 `config.py` 中的 `KNOWLEDGE_BASE_DIR`。

---

## 3. 建库

### 3.1 全量建库（首次使用）

```bash
python indexer.py
```

输出示例：
```
找到 15 个 Markdown 文件，开始切分 ...

  数学\小学\人教版六年级上册\xxx.md  →  187 个单元
  ...

✅ 全量建库完成，共 1234 个题目单元
```

### 3.2 增量更新（新增文件时）

```bash
# 更新单个文件
python indexer.py --file "D:\knowledge_base\数学\小学\新文件.md"

# 更新整个目录
python indexer.py --file "D:\knowledge_base\试卷\2024期末\"
```

---

## 4. 启动 MCP 服务

### 4.1 SSE 模式（推荐）

```bash
python mcp_server.py
# 默认监听 http://0.0.0.0:8000/sse
```

### 4.2 stdio 模式

```bash
python mcp_server.py --stdio
```

---

## 5. Cherry Studio 配置

### SSE 模式配置

在 Cherry Studio 的 MCP 工具设置中，添加一个新的 MCP 服务器：

| 配置项 | 值 |
|--------|-----|
| 名称 | 知识库检索 |
| 类型 | SSE |
| URL | `http://127.0.0.1:8000/sse` |

### stdio 模式配置

```json
{
  "mcpServers": {
    "knowledge_base": {
      "command": "python",
      "args": ["D:\\workspace\\github\\knownledgebase\\mcp_server.py", "--stdio"]
    }
  }
}
```

---

## 6. 使用示例

在 Cherry Studio 中直接问：

> "在数学六年级上册中，找青藏高原上升速度那道题并解释解题思路"

大模型会自动：
1. 调用 `search_knowledge(query="青藏高原、上升速度", subject="数学", mode="phrase")`
2. 获取命中题目的行号和文件路径
3. 调用 `get_context(file_path, line_start, line_end, mode="auto")`
4. 基于返回的原文内容生成解答

---

## 7. MCP 工具参考

### search_knowledge

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `query` | str | ✅ | 搜索关键词 |
| `subject` | str | ❌ | 科目过滤 |
| `grade` | str | ❌ | 年级过滤 |
| `source` | str | ❌ | 来源版本过滤 |
| `mode` | str | ❌ | `phrase`（默认）/ `all` / `fuzzy` |
| `limit` | int | ❌ | 返回条数上限，默认 5 |

### get_context

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `file_path` | str | ✅ | 文件绝对路径 |
| `line_start` | int | ❌ | 起始行号 |
| `line_end` | int | ❌ | 结束行号 |
| `mode` | str | ❌ | `auto`（默认）/ `full` / `question` |

---

## 8. 配置项一览 (config.py)

| 配置项 | 默认值 | 说明 |
|--------|--------|------|
| `MEILI_URL` | `http://127.0.0.1:7700` | Meilisearch 地址 |
| `MEILI_API_KEY` | `""` | API Key（可选） |
| `INDEX_NAME` | `knowledge_base` | 索引名称 |
| `KNOWLEDGE_BASE_DIR` | `D:/knowledge_base` | 知识库根目录 |
| `CONTEXT_CHARS` | `10000` | auto 模式截取字符数 |
| `FILE_SIZE_THRESHOLD_KB` | `50` | 全文/截取的分界阈值 |
| `MCP_PORT` | `8000` | SSE 模式监听端口 |

---

## 9. 注意事项

- **图片题目**：几何图、统计图等核心信息在 `images/` 目录中，检索定位后需手动附上对应图片配合多模态模型使用
- **LaTeX 公式**：`$...$` / `$$...$$` 格式可正常索引，但搜索时建议用中文描述而非公式
- **切分规则调优**：建库前建议先用 `python splitter.py xxx.md` 测试切分效果
- **数据持久化**：Meilisearch 数据存于运行目录的 `data.ms/`，重启服务后自动恢复
