import re
from pathlib import Path
from typing import List, Dict
import config

# 从原逻辑保留：针对严谨排版科目（如数学）的题头识别
QUESTION_PATTERNS = [
    r'^#{1,3}\s+',                  # 标题（作为新题目起点）
    r'^\d+[\.\s]\s*[\u4e00-\u9fa5]',# "1. 中文开头" 或 "1 中文"
    r'^\d+\s+[A-Za-z$\\(（\[]',      # "1 A..." 或 "1 $" 或 "1 ("
    r'^[①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳]', # 带圆圈数字开头
]

IMAGE_PATTERN = re.compile(r'!\[.*?\]\((images/[^)]+)\)')

def _extract_images(text: str) -> List[str]:
    return IMAGE_PATTERN.findall(text)

def _extract_chapter(text: str) -> str:
    first_line = text.split('\n', 1)[0].strip()
    m = re.match(r'^#{1,3}\s+(.*)', first_line)
    return m.group(1).strip() if m else ""

def split_by_regex(lines: List[str], md_file: Path) -> List[Dict]:
    """原版的正则切分法，保证“一题一块”"""
    questions = []
    current_q_lines = []
    current_chapter = ""
    global_line = 0
    q_start_line = 0

    def finalize_question(end_line):
        if not current_q_lines:
            return
        text = '\n'.join(current_q_lines).strip()
        if len(text) > 5:
            questions.append({
                "content": text,
                "line_start": q_start_line + 1,
                "line_end": end_line,
                "source_file": str(md_file.resolve()),
                "images": _extract_images(text),
                "chapter": current_chapter,
            })

    for i, line in enumerate(lines):
        line_stripped = line.strip()

        # Update chapter if it's a heading
        ch_match = re.match(r'^#{1,3}\s+(.*)', line_stripped)
        if ch_match:
            current_chapter = ch_match.group(1).strip()

        is_new_q = False
        for p in QUESTION_PATTERNS:
            if re.match(p, line_stripped):
                is_new_q = True
                break

        if is_new_q and current_q_lines:
            finalize_question(i)
            current_q_lines = []
            q_start_line = i

        current_q_lines.append(line)

    if current_q_lines:
        finalize_question(len(lines))

    return questions

def split_by_overlap(lines: List[str], md_file: Path, chunk_size: int, chunk_overlap: int) -> List[Dict]:
    """针对长文本的滑动窗口切分法"""
    questions = []
    current_chunk_lines = []
    current_len = 0
    current_start = 0
    current_chapter = ""
    
    for i, line in enumerate(lines):
        line_stripped = line.strip()
        
        # 更新 Chapter
        ch_match = re.match(r'^#{1,3}\s+(.*)', line_stripped)
        if ch_match:
            current_chapter = ch_match.group(1).strip()
            
        current_chunk_lines.append(line)
        current_len += len(line) + 1  # 算上换行符
        
        # 达到块大小上限，结算当前块
        if current_len >= chunk_size:
            text = '\n'.join(current_chunk_lines).strip()
            questions.append({
                "content": text,
                "line_start": current_start + 1,
                "line_end": i + 1,
                "source_file": str(md_file.resolve()),
                "images": _extract_images(text),
                "chapter": current_chapter,
            })
            
            # 计算 Overlap
            overlap_lines = []
            overlap_len = 0
            for rev_line in reversed(current_chunk_lines):
                # 至少保留 1 行，且尽量不超过 overlap 阈值 (除非一整行特别长)
                if overlap_len + len(rev_line) > chunk_overlap and len(overlap_lines) > 0:
                    break
                overlap_lines.insert(0, rev_line)
                overlap_len += len(rev_line) + 1
            
            current_chunk_lines = overlap_lines
            current_len = overlap_len
            current_start = i - len(overlap_lines) + 1

    # 结尾遗留块
    if current_chunk_lines:
        text = '\n'.join(current_chunk_lines).strip()
        if len(text) > 10:  # 太短的不算
            questions.append({
                "content": text,
                "line_start": current_start + 1,
                "line_end": len(lines),
                "source_file": str(md_file.resolve()),
                "images": _extract_images(text),
                "chapter": current_chapter,
            })
            
    return questions

def split_questions(md_file: Path, subject: str = "") -> List[Dict]:
    """主切分入口"""
    cfg = config.SPLIT_CONFIG.get(subject, config.SPLIT_CONFIG["default"])
    
    content = ""
    try:
        content = md_file.read_text(encoding="utf-8")
    except Exception as e:
        print(f"读取文件失败 '{md_file}': {e}")
        return []
        
    lines = content.split('\n')
    
    if cfg["use_regex"]:
        return split_by_regex(lines, md_file)
    else:
        return split_by_overlap(lines, md_file, cfg["chunk_size"], cfg["chunk_overlap"])

if __name__ == '__main__':
    # 临时测试
    print("支持科目的动态分块策略。")
