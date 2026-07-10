from __future__ import annotations

import argparse
import html
import json
import os
import re
import socket
import urllib.error
import urllib.request
from collections import Counter
from datetime import datetime
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from project_config import apply_model_environment, load_project_config, resolve_path

_CONFIG = load_project_config()
apply_model_environment(_CONFIG)
DEFAULT_OUT_DIR = resolve_path(_CONFIG, "paths.priority_dir")
DEFAULT_INPUT = DEFAULT_OUT_DIR / "【AI】孟健-OpenClaw实践者社区_知识库语料样例.json"

NAVY = colors.HexColor("#1F1F1F")
ACCENT = colors.HexColor("#D97757")
PAPER = colors.HexColor("#FFFCF9")
CARD_BG = colors.HexColor("#FFF8F3")
BORDER = colors.HexColor("#F0E6DC")
MUTED = colors.HexColor("#6B6766")
TRACK = colors.HexColor("#F5EDE4")
EMERALD = colors.HexColor("#059669")
RED = colors.HexColor("#CC5544")

COARSE_TOPIC_RULES: list[tuple[str, list[str]]] = [
    ("AI Agent / 自动化工作流", ["agent", "智能体", "自动化", "openclaw", "qclaw", "hermes", "bot", "机器人"]),
    ("Claude Code / Codex / 编程助手", ["claude code", "codex", "cursor", "opencode", "代码", "编程", "开发"]),
    ("大模型 / Prompt / 模型能力", ["模型", "gpt", "claude", "gemini", "deepseek", "kimi", "prompt", "token", "推理"]),
    ("知识库 / RAG / 数据资产", ["知识库", "rag", "语料", "向量", "embedding", "文档"]),
    ("工具部署 / 环境 / 报错排查", ["部署", "安装", "报错", "环境", "配置", "docker", "服务器", "windows", "mac"]),
    ("产品化 / 商业化 / 变现", ["产品", "商业", "变现", "赚钱", "收费", "客户", "需求", "交付", "创业"]),
    ("SEO / GEO / 搜索流量", ["seo", "geo", "google", "搜索", "关键词", "排名", "流量"]),
    ("跨境 / 独立站 / Affiliate", ["跨境", "出海", "独立站", "affiliate", "shopify", "wordpress"]),
    ("营销 / 内容 / 红人", ["营销", "内容", "短视频", "直播", "红人", "达人", "素材"]),
    ("资源分享 / 课程 / 活动", ["资源", "课程", "教程", "活动", "文章", "链接", "github", "文件", "分享"]),
]


def md_cell(value: object) -> str:
    return str(value or "").replace("\n", " ").replace("|", r"\|")


def esc(value: object) -> str:
    return html.escape(str(value or ""), quote=False)


def safe_filename(value: str) -> str:
    value = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", value).strip(" .")
    return value or "微信群聊话题索引"


def infer_coarse_topic(text: str, fallback: str) -> str:
    lowered = text.lower()
    scores: Counter[str] = Counter()
    for topic, keywords in COARSE_TOPIC_RULES:
        for keyword in keywords:
            if keyword.lower() in lowered:
                scores[topic] += 1
    if scores:
        return scores.most_common(1)[0][0]
    return fallback


def trim_text(value: object, limit: int = 520) -> str:
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    if len(text) <= limit:
        return text
    return text[: limit - 1] + "…"


def resolve_api() -> tuple[str, str, str]:
    token = os.environ.get("DEEPSEEK_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN")
    if not token:
        raise RuntimeError("AI API credential is not configured")
    base = (
        os.environ.get("DEEPSEEK_BASE_URL")
        or os.environ.get("ANTHROPIC_BASE_URL")
        or "https://api.deepseek.com"
    ).rstrip("/")
    if base.endswith("/anthropic"):
        base = base[: -len("/anthropic")]
    model = os.environ.get("WECHAT_SUMMARY_MODEL", "deepseek-chat")
    return base + "/chat/completions", token, model


def extract_json(text: str) -> dict[str, object]:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?", "", text).strip()
        text = re.sub(r"```$", "", text).strip()
    for candidate in (text,):
        try:
            return json.loads(candidate)
        except json.JSONDecodeError:
            try:
                return json.loads(candidate, strict=False)
            except json.JSONDecodeError:
                pass
    match = re.search(r"\{.*\}", text, re.S)
    if not match:
        raise ValueError("model response does not contain a JSON object")
    candidate = match.group(0)
    try:
        return json.loads(candidate)
    except json.JSONDecodeError:
        return json.loads(candidate, strict=False)


def request_json(prompt: str, max_tokens: int = 3600) -> tuple[dict[str, object], dict[str, object]]:
    endpoint, token, model = resolve_api()
    payload = {
        "model": model,
        "messages": [
            {
                "role": "system",
                "content": (
                    "你是严谨的中文知识库整理员。任务是把微信群消息整理成话题索引，"
                    "必须保留回答者微信名、不同观点、操作步骤、限制条件和资源链接。"
                    "只依据用户提供的记录，不补充外部事实。"
                ),
            },
            {"role": "user", "content": prompt},
        ],
        "temperature": 0.1,
        "max_tokens": max_tokens,
        "response_format": {"type": "json_object"},
    }
    request = urllib.request.Request(
        endpoint,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
    )
    timeout = int(os.environ.get("WECHAT_TOPIC_REQUEST_TIMEOUT", "120"))
    with urllib.request.urlopen(request, timeout=timeout) as response:
        result = json.load(response)
    content = str(result["choices"][0]["message"]["content"])
    return extract_json(content), {
        "model": model,
        "usage": result.get("usage", {}),
    }


def is_transient_network_error(exc: Exception) -> bool:
    if isinstance(exc, (TimeoutError, socket.timeout, urllib.error.URLError)):
        return True
    text = repr(exc).lower()
    return any(marker in text for marker in ["gaierror", "getaddrinfo", "timed out", "timeout"])


def format_resources(resources: list[dict[str, object]]) -> str:
    parts = []
    for resource in resources:
        title = trim_text(resource.get("title") or resource.get("description") or "", 120)
        url = trim_text(resource.get("url") or "", 180)
        resource_type = trim_text(resource.get("resource_type") or "", 40)
        app_name = trim_text(resource.get("app_name") or "", 40)
        detail = " / ".join(part for part in [resource_type, title, app_name, url] if part)
        if detail:
            parts.append(detail)
    return "；".join(parts)


def transcript_line(item: dict[str, object]) -> str:
    resource_text = format_resources(item.get("resources") or [])
    content = trim_text(item.get("content"), 460)
    base = (
        f"[{item.get('time')}] {item.get('sender_name') or '未知成员'} "
        f"({item.get('message_kind') or '消息'} / {item.get('topic') or '未分类'}): {content}"
    )
    if resource_text:
        base += f" [资源: {resource_text}]"
    return base


def chunk_items(
    items: list[dict[str, object]],
    max_chars: int = 9000,
    max_items: int = 70,
) -> list[list[dict[str, object]]]:
    chunks: list[list[dict[str, object]]] = []
    current: list[dict[str, object]] = []
    current_chars = 0
    for item in items:
        line_length = len(transcript_line(item)) + 1
        if current and (current_chars + line_length > max_chars or len(current) >= max_items):
            chunks.append(current)
            current = []
            current_chars = 0
        current.append(item)
        current_chars += line_length
    if current:
        chunks.append(current)
    return chunks


def topic_prompt(group_name: str, chunk: list[dict[str, object]], index: int, total: int) -> str:
    transcript = "\n".join(transcript_line(item) for item in chunk)
    return f"""请把下面这段微信群消息整理成“话题索引”，不是逐条摘要。

群聊：{group_name}
分块：{index}/{total}
时间范围：{chunk[0].get('time')} 至 {chunk[-1].get('time')}
消息数：{len(chunk)}

输出 JSON，不要 Markdown 代码块。结构如下：
{{
  "topics": [
    {{
      "title": "具体话题标题，不要用宽泛分类",
      "time_range": "YYYY-MM-DD HH:MM 至 YYYY-MM-DD HH:MM",
      "what_discussed": "这个话题到底在讨论什么，用2-4句话说明",
      "consensus": "已有共识/较确定结论；没有则写空字符串",
      "disagreements": ["分歧、不同判断或待验证点"],
      "member_viewpoints": [
        {{
          "member": "回答者或给出观点者的微信名字，必须来自聊天记录",
          "viewpoint": "该成员观点总结；合并同一成员在同一话题下的多次发言，不逐条复述",
          "evidence_times": ["该成员相关发言时间，最多4个"]
        }}
      ],
      "resources": [
        {{
          "title": "资料/链接/文件标题",
          "url": "链接，没有则空字符串",
          "sender": "分享者微信名",
          "time": "分享时间",
          "use": "该资源与话题的关系"
        }}
      ],
      "keywords": ["关键词1", "关键词2"]
    }}
  ],
  "ignored_reason": "本分块中被你合并或忽略的低信息闲聊类型"
}}

整理规则：
- 目标是知识库入口，所以要按“问题/话题”组织，而不是按消息顺序罗列。
- 对同一个话题，必须列出不同成员分别给出的观点、建议、经验或操作步骤。
- 提问者如果只是提出问题，没有给观点，可以不放入 member_viewpoints。
- 同一成员多次回答同一话题时，合并成一条观点，并保留关键差异和限制条件。
- 资源链接、文章、飞书/腾讯文档、GitHub、文件名等必须放入 resources，不要遗漏。
- 忽略“哈哈、收到、谢谢、纯表情、无上下文短句”等闲聊。
- 不要编造聊天中没有的事实、职位、身份、链接或结论。
- title 要具体，例如“OpenClaw 是否适合做个人自动化项目”，不要写“AI Agent 讨论”。
- 每个分块最多提取 8 个主要话题；同一话题下每个成员观点控制在 80-160 字。
- 如果有很多细碎问题，优先合并成“同一工具/同一业务问题”的话题，不要无限拆分。

聊天记录：
{transcript}
"""


def normalize_topics(raw_topics: object, chunk: list[dict[str, object]], coarse_topic: str) -> list[dict[str, object]]:
    if not isinstance(raw_topics, list):
        return []
    normalized = []
    for raw in raw_topics:
        if not isinstance(raw, dict):
            continue
        title = trim_text(raw.get("title"), 80)
        if not title:
            continue
        viewpoints = []
        for viewpoint in raw.get("member_viewpoints") or []:
            if not isinstance(viewpoint, dict):
                continue
            member = trim_text(viewpoint.get("member"), 60)
            summary = trim_text(viewpoint.get("viewpoint"), 280)
            if not member or not summary:
                continue
            evidence_times = viewpoint.get("evidence_times") or []
            if not isinstance(evidence_times, list):
                evidence_times = [str(evidence_times)]
            viewpoints.append(
                {
                    "member": member,
                    "viewpoint": summary,
                    "evidence_times": [trim_text(value, 24) for value in evidence_times[:4] if value],
                }
            )
        resources = []
        for resource in raw.get("resources") or []:
            if not isinstance(resource, dict):
                continue
            title_or_url = resource.get("title") or resource.get("url")
            if not title_or_url:
                continue
            resources.append(
                {
                    "title": trim_text(resource.get("title"), 160),
                    "url": trim_text(resource.get("url"), 260),
                    "sender": trim_text(resource.get("sender"), 60),
                    "time": trim_text(resource.get("time"), 24),
                    "use": trim_text(resource.get("use"), 160),
                }
            )
        disagreements = raw.get("disagreements") or []
        if not isinstance(disagreements, list):
            disagreements = [str(disagreements)]
        keywords = raw.get("keywords") or []
        if not isinstance(keywords, list):
            keywords = [str(keywords)]
        topic_text = " ".join(
            [
                title,
                str(raw.get("what_discussed") or ""),
                str(raw.get("consensus") or ""),
                " ".join(str(value) for value in keywords),
            ]
        )
        normalized.append(
            {
                "title": title,
                "coarse_topic": infer_coarse_topic(topic_text, coarse_topic),
                "time_range": trim_text(
                    raw.get("time_range") or f"{chunk[0].get('time')} 至 {chunk[-1].get('time')}",
                    80,
                ),
                "what_discussed": trim_text(raw.get("what_discussed"), 420),
                "consensus": trim_text(raw.get("consensus"), 260),
                "disagreements": [trim_text(value, 180) for value in disagreements if value],
                "member_viewpoints": viewpoints,
                "resources": resources,
                "keywords": [trim_text(value, 40) for value in keywords[:8] if value],
                "source_chunk_time_range": f"{chunk[0].get('time')} 至 {chunk[-1].get('time')}",
                "source_message_count": len(chunk),
            }
        )
    return normalized


def local_fallback_topics(chunk: list[dict[str, object]], coarse_topic: str) -> list[dict[str, object]]:
    speaker_samples: dict[str, list[dict[str, object]]] = {}
    for item in chunk:
        speaker = str(item.get("sender_name") or "未知成员")
        content = trim_text(item.get("content"), 260)
        if not content and not item.get("resources"):
            continue
        speaker_samples.setdefault(speaker, []).append(item)
    viewpoints = []
    for speaker, rows in sorted(speaker_samples.items(), key=lambda pair: -len(pair[1]))[:10]:
        snippets = []
        times = []
        for row in rows[:3]:
            text = trim_text(row.get("content"), 120)
            if text:
                snippets.append(text)
            if row.get("time"):
                times.append(str(row.get("time")))
        if snippets:
            viewpoints.append(
                {
                    "member": speaker,
                    "viewpoint": "；".join(snippets),
                    "evidence_times": times[:4],
                }
            )
    resources = []
    for item in chunk:
        for resource in item.get("resources") or []:
            resources.append(
                {
                    "title": trim_text(resource.get("title") or resource.get("description"), 160),
                    "url": trim_text(resource.get("url"), 260),
                    "sender": trim_text(item.get("sender_name"), 60),
                    "time": trim_text(item.get("time"), 24),
                    "use": "该分块中的相关资源",
                }
            )
    return [
        {
            "title": f"{coarse_topic}（本地降级聚合）",
            "coarse_topic": coarse_topic,
            "time_range": f"{chunk[0].get('time')} 至 {chunk[-1].get('time')}",
            "what_discussed": "AI 接口不可用时生成的本地聚合，只保留发言人和代表性内容，未做深度观点合并。",
            "consensus": "",
            "disagreements": [],
            "member_viewpoints": viewpoints,
            "resources": resources,
            "keywords": [coarse_topic],
            "source_chunk_time_range": f"{chunk[0].get('time')} 至 {chunk[-1].get('time')}",
            "source_message_count": len(chunk),
        }
    ]


def extract_chunk_topics(
    corpus: dict[str, object],
    chunk: list[dict[str, object]],
    index_label: str,
    total_label: str,
    coarse_topic: str,
    use_ai: bool,
) -> tuple[list[dict[str, object]], list[dict[str, object]], list[dict[str, object]]]:
    if not use_ai:
        return local_fallback_topics(chunk, coarse_topic), [], []
    max_attempts = int(os.environ.get("WECHAT_TOPIC_NETWORK_RETRIES", "2"))
    for attempt in range(1, max_attempts + 1):
        try:
            result, meta = request_json(
                topic_prompt(str(corpus.get("group_name") or ""), chunk, index_label, total_label)
            )
            return normalize_topics(result.get("topics"), chunk, coarse_topic), [{"chunk": index_label, **meta}], []
        except Exception as exc:
            if is_transient_network_error(exc) and attempt < max_attempts:
                print(f"[WARN] chunk {index_label} network retry {attempt}/{max_attempts}: {exc!r}")
                continue
            last_exc = exc
            break

    exc = last_exc
    if is_transient_network_error(exc):
        print(f"[WARN] chunk {index_label} fell back locally after network failure: {exc!r}")
        return (
            local_fallback_topics(chunk, coarse_topic),
            [],
            [
                {
                    "chunk": index_label,
                    "time_range": f"{chunk[0].get('time')} 至 {chunk[-1].get('time')}",
                    "error": repr(exc),
                }
            ],
        )
    try:
        # Large chunks sometimes make the model return truncated JSON. Split once and retry
        # before using the extractive fallback.
        if len(chunk) > 1:
            # Resource-heavy chunks can be short by message count but very dense by
            # link metadata. Split them too; otherwise the same invalid JSON pattern
            # repeats and the chunk falls back unnecessarily.
            sub_max_items = 18 if len(chunk) > 12 else max(1, len(chunk) // 2)
            subchunks = chunk_items(chunk, max_chars=3200, max_items=sub_max_items)
            if len(subchunks) > 1 or any(len(subchunk) < len(chunk) for subchunk in subchunks):
                print(f"[WARN] chunk {index_label} failed; retrying as smaller subchunks: {exc!r}")
                retry_topics: list[dict[str, object]] = []
                retry_usage: list[dict[str, object]] = []
                retry_errors: list[dict[str, object]] = []
                depth = index_label.count(".")
                if depth >= 3:
                    raise exc
                for sub_index, subchunk in enumerate(subchunks, start=1):
                    sub_label = f"{index_label}.{sub_index}"
                    print(
                        f"[{sub_label}/{total_label}] retrying: "
                        f"{subchunk[0].get('time')} -> {subchunk[-1].get('time')}"
                    )
                    sub_topics, sub_usage, sub_errors = extract_chunk_topics(
                        corpus,
                        subchunk,
                        sub_label,
                        total_label,
                        coarse_topic,
                        use_ai=True,
                    )
                    retry_topics.extend(sub_topics)
                    retry_usage.extend(sub_usage)
                    retry_errors.extend(sub_errors)
                return retry_topics, retry_usage, retry_errors
            raise exc
        raise exc
    except Exception as exc:
        print(f"[WARN] chunk {index_label} fell back locally: {exc!r}")
        return (
            local_fallback_topics(chunk, coarse_topic),
            [],
            [
                {
                    "chunk": index_label,
                    "time_range": f"{chunk[0].get('time')} 至 {chunk[-1].get('time')}",
                    "error": repr(exc),
                }
            ],
        )


def build_topic_index(corpus: dict[str, object], use_ai: bool = True) -> dict[str, object]:
    items = list(corpus.get("items") or [])
    topics: list[dict[str, object]] = []
    errors: list[dict[str, object]] = []
    usage: list[dict[str, object]] = []
    chunks = chunk_items(items)
    total = len(chunks)
    for idx, chunk in enumerate(chunks, start=1):
        coarse_topic = Counter(str(item.get("topic") or "未分类") for item in chunk).most_common(1)[0][0]
        print(f"[{idx}/{total}] extracting topic index: {chunk[0].get('time')} -> {chunk[-1].get('time')}")
        chunk_topics, chunk_usage, chunk_errors = extract_chunk_topics(
            corpus,
            chunk,
            str(idx),
            str(total),
            coarse_topic,
            use_ai,
        )
        topics.extend(chunk_topics)
        usage.extend(chunk_usage)
        errors.extend(chunk_errors)
    return {
        "group_name": corpus.get("group_name"),
        "source_input": corpus.get("input"),
        "source_message_count": corpus.get("message_count"),
        "effective_message_count": corpus.get("effective_message_count"),
        "filtered_idle_count": corpus.get("filtered_idle_count"),
        "source_resource_count": corpus.get("resource_count"),
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "chunk_count": total,
        "topic_count": len(topics),
        "member_viewpoint_count": sum(len(topic.get("member_viewpoints") or []) for topic in topics),
        "resource_count": sum(len(topic.get("resources") or []) for topic in topics),
        "topics": topics,
        "model_usage": usage,
        "errors": errors,
    }


def write_markdown(payload: dict[str, object], path: Path) -> None:
    topics = list(payload.get("topics") or [])
    topic_counts = Counter(str(topic.get("coarse_topic") or "未分类") for topic in topics)
    lines = [
        f"# {payload.get('group_name')} - 话题索引样例",
        "",
        "## 整理说明",
        "",
        "- 目标：把碎片化消息整理成“话题 -> 成员观点 -> 相关资源”的知识库入口。",
        "- 范围：沿用上一版样例语料，已过滤明显闲聊、纯表情、系统消息和低信息确认。",
        "- 口径：只依据聊天记录；成员观点按微信名合并，不逐条复述原始消息。",
        "- 用途：后续批量处理重点群聊时，可按同一结构输出。",
        "",
        "## 统计",
        "",
        f"- 原始消息数：{payload.get('source_message_count')}",
        f"- 有效消息数：{payload.get('effective_message_count')}",
        f"- 过滤闲聊/低信息消息数：{payload.get('filtered_idle_count')}",
        f"- 生成话题数：{payload.get('topic_count')}",
        f"- 成员观点条目数：{payload.get('member_viewpoint_count')}",
        f"- 关联资源条目数：{payload.get('resource_count')}",
        f"- 分块数：{payload.get('chunk_count')}",
        "",
        "## 话题目录",
        "",
        "| 序号 | 话题 | 时间范围 | 观点成员 | 资源数 | 关键词 |",
        "|---:|---|---|---|---:|---|",
    ]
    for index, topic in enumerate(topics, start=1):
        members = [str(item.get("member")) for item in topic.get("member_viewpoints") or [] if item.get("member")]
        lines.append(
            f"| {index} | {md_cell(topic.get('title'))} | {md_cell(topic.get('time_range'))} | "
            f"{md_cell('、'.join(members[:8]))} | {len(topic.get('resources') or [])} | "
            f"{md_cell('、'.join(str(value) for value in (topic.get('keywords') or [])[:6]))} |"
        )

    lines.extend(["", "## 粗分类覆盖", "", "| 粗分类 | 话题数 |", "|---|---:|"])
    for name, count in topic_counts.most_common():
        lines.append(f"| {md_cell(name)} | {count} |")

    lines.extend(["", "## 话题详情"])
    for index, topic in enumerate(topics, start=1):
        lines.extend(
            [
                "",
                f"### {index:03d}. {topic.get('title')}",
                "",
                f"- 时间范围：{topic.get('time_range')}",
                f"- 原始粗分类：{topic.get('coarse_topic')}",
                f"- 讨论内容：{topic.get('what_discussed')}",
            ]
        )
        if topic.get("consensus"):
            lines.append(f"- 已有共识：{topic.get('consensus')}")
        if topic.get("disagreements"):
            lines.append("- 分歧/待验证：" + "；".join(str(value) for value in topic.get("disagreements") or []))
        lines.extend(["", "#### 成员观点", "", "| 微信名 | 观点总结 | 依据时间 |", "|---|---|---|"])
        viewpoints = topic.get("member_viewpoints") or []
        if viewpoints:
            for viewpoint in viewpoints:
                times = "、".join(str(value) for value in viewpoint.get("evidence_times") or [])
                lines.append(
                    f"| {md_cell(viewpoint.get('member'))} | {md_cell(viewpoint.get('viewpoint'))} | {md_cell(times)} |"
                )
        else:
            lines.append("| - | 本话题未抽取到明确回答者观点。 | - |")
        if topic.get("resources"):
            lines.extend(["", "#### 相关资源", "", "| 时间 | 分享者 | 标题/说明 | 链接 | 用途 |", "|---|---|---|---|---|"])
            for resource in topic.get("resources") or []:
                url = str(resource.get("url") or "")
                link = f"[打开]({url})" if url.startswith(("http://", "https://")) else ""
                title = resource.get("title") or url or "未命名资源"
                lines.append(
                    f"| {md_cell(resource.get('time'))} | {md_cell(resource.get('sender'))} | "
                    f"{md_cell(title)} | {md_cell(link)} | {md_cell(resource.get('use'))} |"
                )
    if payload.get("errors"):
        lines.extend(["", "## 处理异常", "", "| 分块 | 时间范围 | 错误 |", "|---:|---|---|"])
        for error in payload.get("errors") or []:
            lines.append(
                f"| {error.get('chunk')} | {md_cell(error.get('time_range'))} | {md_cell(error.get('error'))} |"
            )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def register_fonts() -> None:
    registered = set(pdfmetrics.getRegisteredFontNames())
    if "MicrosoftYaHei" not in registered:
        pdfmetrics.registerFont(
            TTFont("MicrosoftYaHei", r"C:\Windows\Fonts\msyh.ttc", subfontIndex=0)
        )
    if "MicrosoftYaHei-Bold" not in registered:
        pdfmetrics.registerFont(
            TTFont("MicrosoftYaHei-Bold", r"C:\Windows\Fonts\msyhbd.ttc", subfontIndex=0)
        )
    pdfmetrics.registerFontFamily(
        "MicrosoftYaHei",
        normal="MicrosoftYaHei",
        bold="MicrosoftYaHei-Bold",
    )


class PageNumberCanvas(canvas.Canvas):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved_page_states = []

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        page_count = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self.setFont("MicrosoftYaHei", 7)
            self.setFillColor(MUTED)
            self.drawCentredString(A4[0] / 2, 8 * mm, f"{self._pageNumber} / {page_count}")
            canvas.Canvas.showPage(self)
        canvas.Canvas.save(self)


def pdf_esc(value: object) -> str:
    return html.escape(str(value or ""), quote=False).replace("\n", "<br/>")


def pdf_styles() -> dict[str, ParagraphStyle]:
    sample = getSampleStyleSheet()
    base = ParagraphStyle(
        "TopicBase",
        parent=sample["BodyText"],
        fontName="MicrosoftYaHei",
        fontSize=8.4,
        leading=13.2,
        textColor=NAVY,
        wordWrap="CJK",
        alignment=TA_LEFT,
        spaceAfter=1.8 * mm,
    )
    return {
        "base": base,
        "small": ParagraphStyle(
            "TopicSmall",
            parent=base,
            fontSize=7.2,
            leading=10.2,
            textColor=MUTED,
            spaceAfter=0.8 * mm,
        ),
        "tiny": ParagraphStyle(
            "TopicTiny",
            parent=base,
            fontSize=6.6,
            leading=9.2,
            textColor=MUTED,
            spaceAfter=0.4 * mm,
        ),
        "eyebrow": ParagraphStyle(
            "TopicEyebrow",
            parent=base,
            fontName="MicrosoftYaHei-Bold",
            fontSize=7.6,
            leading=10,
            textColor=ACCENT,
            alignment=TA_CENTER,
            spaceAfter=1.5 * mm,
        ),
        "title": ParagraphStyle(
            "TopicTitle",
            parent=base,
            fontName="MicrosoftYaHei-Bold",
            fontSize=19,
            leading=25,
            textColor=NAVY,
            alignment=TA_CENTER,
            spaceAfter=2 * mm,
        ),
        "subtitle": ParagraphStyle(
            "TopicSubtitle",
            parent=base,
            fontSize=8,
            leading=12,
            textColor=MUTED,
            alignment=TA_CENTER,
            spaceAfter=5 * mm,
        ),
        "section": ParagraphStyle(
            "TopicSection",
            parent=base,
            fontName="MicrosoftYaHei-Bold",
            fontSize=12.5,
            leading=17,
            textColor=NAVY,
            spaceBefore=5 * mm,
            spaceAfter=2.5 * mm,
        ),
        "topic_title": ParagraphStyle(
            "TopicDetailTitle",
            parent=base,
            fontName="MicrosoftYaHei-Bold",
            fontSize=10.2,
            leading=14.5,
            textColor=NAVY,
            spaceBefore=3 * mm,
            spaceAfter=1.2 * mm,
            keepWithNext=True,
        ),
        "label": ParagraphStyle(
            "TopicLabel",
            parent=base,
            fontName="MicrosoftYaHei-Bold",
            fontSize=8.1,
            leading=11.5,
            textColor=ACCENT,
            spaceBefore=1.5 * mm,
            spaceAfter=1 * mm,
        ),
        "stat": ParagraphStyle(
            "TopicStat",
            parent=base,
            fontName="MicrosoftYaHei-Bold",
            fontSize=12,
            leading=15,
            textColor=ACCENT,
            alignment=TA_CENTER,
            spaceAfter=0.6 * mm,
        ),
        "stat_label": ParagraphStyle(
            "TopicStatLabel",
            parent=base,
            fontSize=7,
            leading=9,
            textColor=MUTED,
            alignment=TA_CENTER,
            spaceAfter=0,
        ),
    }


def pdf_para(value: object, style: ParagraphStyle) -> Paragraph:
    return Paragraph(pdf_esc(value), style)


def pdf_bullet(value: object, style: ParagraphStyle, color: colors.Color = ACCENT) -> Paragraph:
    return Paragraph(f'<font color="{color.hexval()}">•</font> {pdf_esc(value)}', style)


def pdf_section(title: str, st: dict[str, ParagraphStyle]) -> Paragraph:
    return Paragraph(f'<font color="{ACCENT.hexval()}">●</font> {pdf_esc(title)}', st["section"])


def pdf_table(
    headers: list[str],
    rows: list[list[object]],
    st: dict[str, ParagraphStyle],
    col_widths: list[float],
    body_style: str = "small",
) -> Table:
    data = [[Paragraph(pdf_esc(cell), st["label"]) for cell in headers]]
    data.extend([[Paragraph(pdf_esc(cell), st[body_style]) for cell in row] for row in rows])
    table = Table(data, colWidths=col_widths, repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), TRACK),
                ("TEXTCOLOR", (0, 0), (-1, 0), NAVY),
                ("BOX", (0, 0), (-1, -1), 0.45, BORDER),
                ("INNERGRID", (0, 0), (-1, -1), 0.3, BORDER),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ]
        )
    )
    return table


def pdf_stats_grid(payload: dict[str, object], st: dict[str, ParagraphStyle], width: float) -> Table:
    values = [
        (payload.get("source_message_count"), "原始消息"),
        (payload.get("effective_message_count"), "有效消息"),
        (payload.get("topic_count"), "话题数"),
        (payload.get("member_viewpoint_count"), "成员观点"),
        (payload.get("resource_count"), "资源条目"),
    ]
    cells = [
        [Paragraph(pdf_esc(value), st["stat"]), Paragraph(label, st["stat_label"])]
        for value, label in values
    ]
    table = Table([cells], colWidths=[width / len(values)] * len(values))
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), CARD_BG),
                ("BOX", (0, 0), (-1, -1), 0.5, BORDER),
                ("INNERGRID", (0, 0), (-1, -1), 0.35, BORDER),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    return table


def write_pdf(payload: dict[str, object], path: Path) -> None:
    register_fonts()
    topics = list(payload.get("topics") or [])
    topic_counts = Counter(str(topic.get("coarse_topic") or "未分类") for topic in topics)
    path.parent.mkdir(parents=True, exist_ok=True)
    st = pdf_styles()
    doc = SimpleDocTemplate(
        str(path),
        pagesize=A4,
        rightMargin=14 * mm,
        leftMargin=14 * mm,
        topMargin=14 * mm,
        bottomMargin=15 * mm,
        title=f"{payload.get('group_name')} - 话题索引",
        author="Codex",
    )
    width = doc.width
    story: list[object] = [
        Spacer(1, 6 * mm),
        Paragraph("WECHAT TOPIC INDEX", st["eyebrow"]),
        Paragraph(f"{pdf_esc(payload.get('group_name'))}<br/>话题索引", st["title"]),
        Paragraph(
            f"生成时间：{pdf_esc(payload.get('generated_at'))} · "
            "结构：话题 / 成员观点 / 相关资源",
            st["subtitle"],
        ),
        pdf_stats_grid(payload, st, width),
        Spacer(1, 4 * mm),
        pdf_bullet("本 PDF 只展示已整理后的话题和观点摘要，不包含完整聊天原文。", st["base"], RED),
        pdf_bullet("成员观点按微信名聚合；文章、文件、文档和链接被挂到相关话题下。", st["base"], EMERALD),
    ]

    story.append(pdf_section("主题分布", st))
    rows = [[name, count] for name, count in topic_counts.most_common()]
    story.append(pdf_table(["粗分类", "话题数"], rows, st, [width * 0.75, width * 0.25]))

    story.append(PageBreak())
    story.append(pdf_section("话题目录", st))
    directory_rows = []
    for index, topic in enumerate(topics, start=1):
        members = [str(item.get("member")) for item in topic.get("member_viewpoints") or [] if item.get("member")]
        directory_rows.append(
            [
                index,
                topic.get("title"),
                topic.get("time_range"),
                "、".join(members[:6]),
                len(topic.get("resources") or []),
            ]
        )
    story.append(
        pdf_table(
            ["序号", "话题", "时间范围", "观点成员", "资源"],
            directory_rows,
            st,
            [10 * mm, width * 0.34, width * 0.23, width * 0.31, 11 * mm],
            body_style="tiny",
        )
    )

    story.append(PageBreak())
    story.append(pdf_section("话题详情", st))
    for index, topic in enumerate(topics, start=1):
        story.append(Paragraph(f"{index:03d}. {pdf_esc(topic.get('title'))}", st["topic_title"]))
        story.append(
            Paragraph(
                f'<font color="{MUTED.hexval()}">时间：</font>{pdf_esc(topic.get("time_range"))}　'
                f'<font color="{MUTED.hexval()}">分类：</font>{pdf_esc(topic.get("coarse_topic"))}',
                st["small"],
            )
        )
        if topic.get("what_discussed"):
            story.append(pdf_bullet(f"讨论内容：{topic.get('what_discussed')}", st["base"]))
        if topic.get("consensus"):
            story.append(pdf_bullet(f"已有共识：{topic.get('consensus')}", st["base"], EMERALD))
        if topic.get("disagreements"):
            story.append(pdf_bullet("分歧/待验证：" + "；".join(str(value) for value in topic.get("disagreements") or []), st["base"], RED))

        viewpoints = list(topic.get("member_viewpoints") or [])
        if viewpoints:
            story.append(Paragraph("成员观点", st["label"]))
            viewpoint_rows = []
            for viewpoint in viewpoints:
                times = "、".join(str(value) for value in viewpoint.get("evidence_times") or [])
                viewpoint_rows.append(
                    [
                        trim_text(viewpoint.get("member"), 42),
                        trim_text(viewpoint.get("viewpoint"), 360),
                        trim_text(times, 90),
                    ]
                )
            story.append(
                pdf_table(
                    ["微信名", "观点总结", "依据时间"],
                    viewpoint_rows,
                    st,
                    [width * 0.18, width * 0.60, width * 0.22],
                )
            )

        resources = list(topic.get("resources") or [])
        if resources:
            story.append(Paragraph("相关资源", st["label"]))
            resource_rows = []
            for resource in resources:
                title = resource.get("title") or resource.get("url") or "未命名资源"
                url = str(resource.get("url") or "")
                sender = resource.get("sender") or ""
                time = resource.get("time") or ""
                use = resource.get("use") or ""
                if url.startswith(("http://", "https://")):
                    href = html.escape(url, quote=True)
                    link_text = f'<a href="{href}" color="{ACCENT.hexval()}">打开链接</a>'
                else:
                    link_text = ""
                resource_rows.append(
                    [
                        trim_text(time, 22),
                        trim_text(sender, 36),
                        trim_text(title, 120),
                        link_text or trim_text(url, 80),
                        trim_text(use, 150),
                    ]
                )
            story.append(
                pdf_table(
                    ["时间", "分享者", "标题/说明", "链接", "用途"],
                    resource_rows,
                    st,
                    [width * 0.16, width * 0.15, width * 0.30, width * 0.12, width * 0.27],
                    body_style="tiny",
                )
            )
        story.append(Spacer(1, 1.6 * mm))

    if payload.get("errors"):
        story.append(PageBreak())
        story.append(pdf_section("处理异常", st))
        rows = [
            [error.get("chunk"), error.get("time_range"), error.get("error")]
            for error in payload.get("errors") or []
        ]
        story.append(pdf_table(["分块", "时间范围", "错误"], rows, st, [20 * mm, 55 * mm, width - 75 * mm]))

    doc.build(story, canvasmaker=PageNumberCanvas)


def main() -> None:
    parser = argparse.ArgumentParser(description="Build topic/member viewpoint index from a chat corpus JSON.")
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    parser.add_argument("--from-index-json", type=Path, help="Render Markdown/PDF from an existing topic-index JSON.")
    parser.add_argument("--no-ai", action="store_true", help="Use local extractive fallback only.")
    args = parser.parse_args()

    args.out_dir.mkdir(parents=True, exist_ok=True)
    if args.from_index_json:
        payload = json.loads(args.from_index_json.read_text(encoding="utf-8"))
    else:
        corpus = json.loads(args.input.read_text(encoding="utf-8"))
        payload = build_topic_index(corpus, use_ai=not args.no_ai)
    group_name = str(payload.get("group_name") or "微信群聊")
    stem = safe_filename(group_name)
    json_path = args.out_dir / f"{stem}_话题索引样例.json"
    md_path = args.out_dir / f"{stem}_话题索引样例.md"
    pdf_path = args.out_dir / f"{stem}_话题索引样例.pdf"
    if not args.from_index_json:
        json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    write_markdown(payload, md_path)
    write_pdf(payload, pdf_path)
    print("[OK] topic viewpoint index:")
    print(f"  markdown: {md_path.resolve()}")
    print(f"  json: {json_path.resolve()}")
    print(f"  pdf: {pdf_path.resolve()}")
    print(
        "  stats: "
        f"topics={payload['topic_count']}, "
        f"member_viewpoints={payload['member_viewpoint_count']}, "
        f"resources={payload['resource_count']}, "
        f"errors={len(payload['errors'])}"
    )


if __name__ == "__main__":
    main()
