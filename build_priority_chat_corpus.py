from __future__ import annotations

import argparse
import csv
import html
import json
import re
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path


DEFAULT_SCAN_JSON = Path("导出的聊天记录") / "群聊扫描" / "微信群聊分类清单.json"
DEFAULT_EXPORT_ROOT = Path("导出的聊天记录") / "重点群聊" / "exports"
DEFAULT_OUT_DIR = Path("导出的聊天记录") / "重点群聊"

PRIORITY_GROUPS = [
    "【AI】 清华姜学长AI学习交流群",
    "【AI】通往AGI之路🌈",
    "【AI】智见未来-AI应用交流",
    "【AI】孟健-OpenClaw实践者社区",
    "Terry的 AI Agent学习群",
    "【SEO】Emma的外贸SEO&GEO增长社",
    "dontbesilent 聊赚钱的群",
    "Claude code 训练营第二期",
    "Claude code 训练营第三期",
    "【联盟】独立站Affiliate VIP （2）韦恩",
    "2026 磊哥出海圈",
    "Yoga的（季度）跨境操盘手实战圈",
    "跨境百人行",
    "【独立站】WordPress Bricks builder交流群",
    "西西酱和她的朋友们2群",
    "西西酱的跨境交流群",
    "大琇的海外营销小屋",
    "王师傅海外营销训练营",
    "海外本地化内容训练营",
    "海外红人营销交流群",
]

TOPIC_RULES: list[tuple[str, list[str]]] = [
    (
        "AI Agent / 自动化工作流",
        ["agent", "智能体", "自动化", "workflow", "工作流", "mcp", "openclaw", "claw", "bot"],
    ),
    (
        "Claude Code / Codex / 编程助手",
        ["claude code", "claude", "codex", "cursor", "windsurf", "代码", "编程", "开发", "repo", "github"],
    ),
    (
        "大模型 / Prompt / 模型能力",
        ["gpt", "模型", "prompt", "提示词", "上下文", "token", "推理", "多模态", "llm", "deepseek"],
    ),
    (
        "知识库 / RAG / 数据资产",
        ["知识库", "rag", "语料", "embedding", "向量", "数据库", "文档", "资料", "数据资产", "检索"],
    ),
    (
        "工具部署 / 环境 / 报错排查",
        ["部署", "安装", "报错", "环境", "配置", "api", "key", "代理", "docker", "服务器", "终端"],
    ),
    (
        "产品化 / 商业化 / 变现",
        ["产品", "商业", "变现", "收费", "价格", "客户", "需求", "交付", "创业", "赚钱", "案例"],
    ),
    (
        "SEO / GEO / 搜索流量",
        ["seo", "geo", "google", "搜索", "关键词", "外链", "收录", "排名", "流量"],
    ),
    (
        "跨境 / 独立站 / Affiliate",
        ["跨境", "出海", "独立站", "affiliate", "联盟", "shopify", "wordpress", "bricks", "亚马逊", "amazon"],
    ),
    (
        "营销 / 内容 / 红人",
        ["营销", "内容", "红人", "达人", "小红书", "短视频", "直播", "素材", "投流", "私域", "mcn"],
    ),
    (
        "资源分享 / 课程 / 活动",
        ["资源", "课程", "训练营", "公开课", "活动", "直播", "链接", "教程", "手册", "资料", "文章", "分享"],
    ),
    (
        "问答求助 / 经验建议",
        ["请问", "怎么", "如何", "有没有", "求", "问题", "建议", "推荐", "为什么", "是否", "吗"],
    ),
]

PROFESSIONAL_KEYWORDS = {
    keyword.lower()
    for _, keywords in TOPIC_RULES
    for keyword in keywords
} | {
    "ai",
    "sop",
    "api",
    "saas",
    "roi",
    "增长",
    "获客",
    "投放",
    "运营",
    "供应链",
    "选品",
    "转化",
    "复盘",
    "策略",
    "框架",
}

IDLE_PATTERNS = [
    r"^哈+$",
    r"^哈哈+",
    r"^谢谢$",
    r"^感谢$",
    r"^收到$",
    r"^好的?$",
    r"^可以$",
    r"^牛+$",
    r"^赞+$",
    r"^666+$",
    r"^\+1$",
    r"^mark$",
    r"^蹲$",
    r"^早+$",
    r"^晚安$",
    r"^已阅$",
    r"^\[表情\]$",
    r"^\[图片\]$",
    r"^\[视频\]$",
    r"^\[语音\]$",
    r"^拍了拍",
]

URL_RE = re.compile(r"https?://[^\s<>'\"，。；;、\]\)）]+", re.I)
MEDIA_URL_HINTS = (
    "emoji.qpic.cn",
    "mmsns.qpic.cn",
    "mmbiz.qpic.cn",
    "shmmsns.qpic.cn",
    "wx.qlogo.cn",
    "dldir1v6.qq.com",
    "vweixinf.tc.qq.com",
    "support.weixin.qq.com/security/readtemplate",
    "support.weixin.qq.com/update",
    "wxapp.tc.qq.com",
)


def normalize_name(value: str) -> str:
    value = value.lower()
    value = re.sub(r"[\s【】\[\]（）()｜|·~～\-—_：:，,。.!！?？\"'“”‘’🔥🌈🟠🍵🚢]", "", value)
    return value


def md_cell(value: object) -> str:
    return str(value or "").replace("\n", " ").replace("|", r"\|")


def clean_xml_text(value: str | None) -> str:
    if not value:
        return ""
    value = re.sub(r"<!\[CDATA\[(.*?)\]\]>", r"\1", value, flags=re.S)
    return html.unescape(re.sub(r"\s+", " ", value)).strip()


def first_text(root: ET.Element, paths: list[str]) -> str:
    for path in paths:
        value = clean_xml_text(root.findtext(path))
        if value:
            return value
    return ""


def xml_fragment(raw: str) -> str:
    candidates = [raw.find("<?xml"), raw.find("<msg"), raw.find("<appmsg")]
    positions = [position for position in candidates if position >= 0]
    if not positions:
        return ""
    return raw[min(positions) :].strip()


def parse_app_resource(row: dict[str, object]) -> dict[str, object] | None:
    raw = str(row.get("raw_content") or "")
    fragment = xml_fragment(raw)
    if not fragment:
        return None
    try:
        root = ET.fromstring(fragment)
    except ET.ParseError:
        return None
    appmsg = root.find(".//appmsg")
    if appmsg is None:
        return None
    app_type = first_text(appmsg, ["type", ".//type"])
    title = first_text(appmsg, ["title", ".//title"])
    description = first_text(appmsg, ["des", ".//des"])
    url = first_text(appmsg, ["url", ".//url", "lowurl", ".//lowurl"])
    app_name = first_text(appmsg, ["appname", ".//appname", "sourcedisplayname", ".//sourcedisplayname"])
    file_ext = first_text(appmsg, [".//fileext"])
    if app_type == "57" and not url:
        return None
    if url and any(hint in url.lower() for hint in MEDIA_URL_HINTS):
        unsupported_title = any(
            marker in title for marker in ("当前版本", "目前的 WeChat 版本", "不支持展示", "請更新")
        )
        if unsupported_title:
            return None
    if not any([title, description, url, file_ext]):
        return None
    if app_type == "6":
        resource_type = f"文件{'.' + file_ext if file_ext else ''}"
    elif app_type in {"5", "51"}:
        resource_type = "文章/网页链接"
    elif app_type in {"33", "36"}:
        resource_type = "小程序/应用分享"
    elif app_type == "19":
        resource_type = "聊天记录/合集分享"
    else:
        resource_type = f"应用消息{':' + app_type if app_type else ''}"
    return {
        "resource_type": resource_type,
        "title": title or str(row.get("content") or ""),
        "description": description,
        "url": url,
        "app_name": app_name,
        "app_type": app_type,
    }


def extract_urls(row: dict[str, object]) -> list[str]:
    text = html.unescape(str(row.get("content") or ""))
    urls = []
    seen = set()
    for match in URL_RE.finditer(text):
        url = match.group(0).rstrip(".,;:!?)]}）】")
        lowered = url.lower()
        if any(hint in lowered for hint in MEDIA_URL_HINTS):
            continue
        if url not in seen:
            seen.add(url)
            urls.append(url)
    return urls


def extract_resources(row: dict[str, object]) -> list[dict[str, object]]:
    resources: list[dict[str, object]] = []
    app_resource = parse_app_resource(row)
    if app_resource is not None:
        resources.append(app_resource)
    kind = str(row.get("message_kind") or "")
    urls = [] if kind in {"图片", "表情", "视频", "语音"} and not resources else extract_urls(row)
    existing_urls = {str(item.get("url") or "") for item in resources}
    for url in urls:
        if url in existing_urls:
            continue
        resources.append(
            {
                "resource_type": "原始链接",
                "title": str(row.get("content") or "")[:120],
                "description": "",
                "url": url,
                "app_name": "",
                "app_type": "",
            }
        )
    return resources


def load_scan(path: Path) -> list[dict[str, object]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return list(data["rows"])


def match_priority_groups(scan_rows: list[dict[str, object]]) -> list[dict[str, object]]:
    by_norm = {normalize_name(str(row["name"])): row for row in scan_rows}
    results = []
    for wanted in PRIORITY_GROUPS:
        wanted_norm = normalize_name(wanted)
        match = by_norm.get(wanted_norm)
        if match is None:
            candidates = [
                row
                for row in scan_rows
                if wanted_norm in normalize_name(str(row["name"]))
                or normalize_name(str(row["name"])) in wanted_norm
            ]
            match = max(candidates, key=lambda row: int(row.get("message_count") or 0)) if candidates else None
        if match is None:
            results.append({"wanted_name": wanted, "matched": False})
        else:
            results.append(
                {
                    "wanted_name": wanted,
                    "matched": True,
                    "name": match["name"],
                    "chat_id": match["chat_id"],
                    "category": match["category"],
                    "first_message_time": match["first_message_time"],
                    "last_active_time": match["last_active_time"],
                    "member_count": match["member_count"],
                    "message_count": match["message_count"],
                    "activity": match["activity"],
                }
            )
    return results


def write_priority_list(rows: list[dict[str, object]], out_dir: Path) -> dict[str, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d")
    csv_path = out_dir / f"重点群聊清单_{stamp}.csv"
    json_path = out_dir / f"重点群聊清单_{stamp}.json"
    md_path = out_dir / f"重点群聊清单_{stamp}.md"

    fields = [
        "wanted_name",
        "matched",
        "name",
        "chat_id",
        "category",
        "first_message_time",
        "last_active_time",
        "member_count",
        "message_count",
        "activity",
    ]
    with csv_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    json_path.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = [
        "# 重点群聊清单",
        "",
        f"- 生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        f"- 目标群数：{len(rows)}",
        f"- 成功匹配：{sum(1 for row in rows if row.get('matched'))}",
        "",
        "| 输入群名 | 匹配群名 | 群ID | 分类 | 第一条消息 | 最近活跃 | 成员数 | 消息数 |",
        "|---|---|---|---|---|---|---:|---:|",
    ]
    for row in rows:
        lines.append(
            f"| {md_cell(row.get('wanted_name'))} | {md_cell(row.get('name') or '未匹配')} | "
            f"{md_cell(row.get('chat_id'))} | {md_cell(row.get('category'))} | "
            f"{md_cell(row.get('first_message_time'))} | {md_cell(row.get('last_active_time'))} | "
            f"{row.get('member_count') or 0} | {row.get('message_count') or 0} |"
        )
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {"csv": csv_path, "json": json_path, "markdown": md_path}


def is_idle_message(row: dict[str, object], resources: list[dict[str, object]] | None = None) -> bool:
    if resources:
        return False
    kind = str(row.get("message_kind") or "")
    if kind == "系统":
        return True
    content = re.sub(r"\s+", " ", str(row.get("content") or "")).strip()
    if not content:
        return True
    lowered = content.lower()
    if kind in {"图片", "表情", "视频", "语音"} and lowered in {
        "[图片]",
        "[表情]",
        "[视频]",
        "[语音]",
    }:
        return True
    if any(re.search(pattern, lowered) for pattern in IDLE_PATTERNS):
        return True
    stripped = re.sub(r"[\W_]+", "", lowered, flags=re.UNICODE)
    has_professional = any(keyword in lowered for keyword in PROFESSIONAL_KEYWORDS)
    if len(stripped) <= 2 and not has_professional and ("?" not in content and "？" not in content):
        return True
    return False


def classify_topic(content: str) -> str:
    lowered = content.lower()
    scores: Counter[str] = Counter()
    for topic, keywords in TOPIC_RULES:
        for keyword in keywords:
            if keyword.lower() in lowered:
                scores[topic] += 1
    if scores:
        return scores.most_common(1)[0][0]
    return "其他专业讨论"


def load_jsonl(path: Path) -> list[dict[str, object]]:
    rows = []
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            rows.append(json.loads(line))
    return rows


def build_corpus(
    input_jsonl: Path,
    group_name: str,
    out_dir: Path,
    suffix: str = "知识库语料样例",
) -> dict[str, Path]:
    messages = load_jsonl(input_jsonl)
    effective = []
    resource_index = []
    idle_count = 0
    for row in messages:
        resources = extract_resources(row)
        if is_idle_message(row, resources):
            idle_count += 1
            continue
        content = re.sub(r"\s+", " ", str(row.get("content") or "")).strip()
        topic_text = content + " " + " ".join(
            f"{item.get('title', '')} {item.get('description', '')} {item.get('url', '')}"
            for item in resources
        )
        topic = "资源分享 / 课程 / 活动" if resources else classify_topic(topic_text)
        item = {
            "time": row.get("time"),
            "sender_name": row.get("sender_name") or "系统",
            "message_kind": row.get("message_kind") or "其他",
            "topic": topic,
            "content": content,
            "resources": resources,
            "source_db": row.get("source_db"),
            "local_id": row.get("local_id"),
        }
        effective.append(item)
        for resource in resources:
            resource_index.append(
                {
                    "time": item["time"],
                    "sender_name": item["sender_name"],
                    "topic": topic,
                    "content": content,
                    **resource,
                }
            )

    out_dir.mkdir(parents=True, exist_ok=True)
    safe_group = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", group_name).strip(" .") or "样例群"
    json_path = out_dir / f"{safe_group}_{suffix}.json"
    md_path = out_dir / f"{safe_group}_{suffix}.md"

    by_topic: dict[str, list[dict[str, object]]] = defaultdict(list)
    for item in effective:
        by_topic[str(item["topic"])].append(item)

    payload = {
        "group_name": group_name,
        "input": str(input_jsonl.resolve()),
        "message_count": len(messages),
        "effective_message_count": len(effective),
        "filtered_idle_count": idle_count,
        "retention_rate_estimate": round(len(effective) / max(1, len(messages)), 4),
        "topic_counts": dict(Counter(item["topic"] for item in effective)),
        "resource_count": len(resource_index),
        "resource_index": resource_index,
        "items": effective,
    }
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = [
        f"# {group_name} - 知识库语料样例",
        "",
        "## 整理说明",
        "",
        "- 范围：从导出文件第一条消息到最后一条消息。",
        "- 过滤：去掉明显系统消息、纯表情/图片占位、寒暄、极短确认类水群内容。",
        "- 保留：职场、AI、营销、产品、工具、跨境、SEO/GEO、问答求助、资源分享等信息。",
        "- 呈现：按话题聚合；每条保留时间、发言人和原始有效内容，便于后续进入 AI 知识库。",
        "",
        "## 统计",
        "",
        f"- 原始消息数：{len(messages)}",
        f"- 保留有效消息数：{len(effective)}",
        f"- 过滤闲聊/低信息消息数：{idle_count}",
        f"- 保留比例估算：{payload['retention_rate_estimate']:.2%}",
        f"- 资源/链接条目数：{len(resource_index)}",
        "",
        "## 话题索引",
        "",
        "| 话题 | 有效消息数 | 主要发言人 |",
        "|---|---:|---|",
    ]
    topic_order = sorted(by_topic, key=lambda topic: (-len(by_topic[topic]), topic))
    for topic in topic_order:
        speakers = Counter(str(item["sender_name"]) for item in by_topic[topic]).most_common(6)
        lines.append(
            f"| {md_cell(topic)} | {len(by_topic[topic])} | "
            f"{md_cell('、'.join(f'{name}({count})' for name, count in speakers))} |"
        )

    lines.append("")
    lines.append("## 资源/链接索引")
    lines.append("")
    lines.append("| 时间 | 发言人 | 类型 | 标题/说明 | 链接 | 关联话题 |")
    lines.append("|---|---|---|---|---|---|")
    for resource in resource_index:
        title_parts = [
            str(resource.get("title") or ""),
            str(resource.get("description") or ""),
            str(resource.get("app_name") or ""),
        ]
        title = " / ".join(part for part in title_parts if part)
        if not title:
            title = str(resource.get("content") or "")[:120]
        lines.append(
            f"| {md_cell(resource.get('time'))} | {md_cell(resource.get('sender_name'))} | "
            f"{md_cell(resource.get('resource_type'))} | {md_cell(title)} | "
            f"{md_cell(resource.get('url'))} | {md_cell(resource.get('topic'))} |"
        )

    lines.append("")
    lines.append("## 按话题整理")
    for topic in topic_order:
        items = by_topic[topic]
        speaker_counts = Counter(str(item["sender_name"]) for item in items)
        lines.extend(
            [
                "",
                f"### {topic}",
                "",
                f"- 讨论的话题：{topic}",
                f"- 有效消息数：{len(items)}",
                f"- 参与者：{', '.join(name for name, _ in speaker_counts.most_common(12))}",
                "",
                "#### 不同人的观点 / 信息原文",
                "",
            ]
        )
        for item in items:
            if item.get("resources"):
                links = "；".join(
                    " / ".join(
                        part
                        for part in [
                            str(resource.get("resource_type") or ""),
                            str(resource.get("title") or ""),
                            str(resource.get("url") or ""),
                        ]
                        if part
                    )
                    for resource in item["resources"]
                )
                resource_suffix = f"（资源：{md_cell(links)}）"
            else:
                resource_suffix = ""
            lines.append(
                f"- [{item['time']}] **{md_cell(item['sender_name'])}**：{md_cell(item['content'])}{resource_suffix}"
            )
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {"markdown": md_path, "json": json_path}


def main() -> None:
    parser = argparse.ArgumentParser(description="Build priority group list and one sample corpus.")
    parser.add_argument("--scan-json", type=Path, default=DEFAULT_SCAN_JSON)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    parser.add_argument("--sample-jsonl", type=Path)
    parser.add_argument("--sample-group", default="【AI】孟健-OpenClaw实践者社区")
    args = parser.parse_args()

    rows = match_priority_groups(load_scan(args.scan_json))
    paths = write_priority_list(rows, args.out_dir)
    print("[OK] priority list:")
    for key, path in paths.items():
        print(f"  {key}: {path.resolve()}")

    if args.sample_jsonl:
        corpus_paths = build_corpus(args.sample_jsonl, args.sample_group, args.out_dir)
        print("[OK] sample corpus:")
        for key, path in corpus_paths.items():
            print(f"  {key}: {path.resolve()}")


if __name__ == "__main__":
    main()
