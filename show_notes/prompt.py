"""Rendering for the versioned prompt file prompts/ip.show_notes.v1.md."""

from __future__ import annotations

from pathlib import Path

from .chapters import Chapter
from .config import ProjectConfig

PROMPT_PATH = Path(__file__).resolve().parents[1] / "prompts" / "ip.show_notes.v1.md"


def load_template(path: str | Path | None = None) -> str:
    return Path(path or PROMPT_PATH).read_text(encoding="utf-8")


def render_prompt(
    config: ProjectConfig,
    transcript: str,
    chapters: tuple[Chapter, ...],
    chapter_status: str,
    template: str | None = None,
) -> str:
    """Append the structured input block to the versioned prompt template."""
    template = template if template is not None else load_template()
    facts = "\n".join(f"- {fact.fact_id}｜{fact.label}｜{fact.text}" for fact in config.guest_facts)
    chapter_lines = "\n".join(f"{chapter.start}-{chapter.end} {chapter.title}" for chapter in chapters)
    sections = [
        template.rstrip(),
        "",
        "===== 输入：项目配置 =====",
        f"栏目类型：{config.show_type_label}（{config.show_type}）",
        f"栏目名称：{config.show_name}",
        f"嘉宾显示名：{config.guest_display_name}",
        "嘉宾公开信息（guest_bio 的唯一事实来源，逐条照抄，允许拼接，不得改写）：",
        facts,
        f"可用品牌白名单：{'、'.join(config.allowed_brands)}",
        "",
        f"===== 输入：章节时间轴（status={chapter_status}）=====",
        chapter_lines,
        "（调用代码会把该列表逐字写入 timeline，模型不要生成 timeline 字段。）",
        "",
        "===== 输入：脱敏转写稿 =====",
        transcript.strip(),
        "",
    ]
    return "\n".join(sections)
