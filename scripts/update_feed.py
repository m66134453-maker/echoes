import json
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import feedparser
import requests
from bs4 import BeautifulSoup
from google import genai
from google.genai import types

ROOT = Path(__file__).resolve().parent.parent
SOURCES_FILE = ROOT / "config" / "sources.json"
FEED_FILE = ROOT / "data" / "feed.json"
STATUS_FILE = ROOT / "data" / "status.json"

LOOKBACK_DAYS = 7
MAX_ITEMS_TO_KEEP = 120

client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])


def clean_html(raw_html: str) -> str:
    if not raw_html:
        return ""
    soup = BeautifulSoup(raw_html, "html.parser")
    text = soup.get_text(separator="\n")
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()[:6000]


def is_valid_http_url(val: str) -> bool:
    if not val or not isinstance(val, str):
        return False
    s = val.strip()
    return s.startswith("https://") or s.startswith("http://")


def resolve_entry_link(entry, fallback_url: str) -> str:
    candidates = []
    if entry.get("link"):
        candidates.append(str(entry.get("link")).strip())

    for l in entry.get("links") or []:
        href = l.get("href") if isinstance(l, dict) else getattr(l, "href", "")
        if href:
            candidates.append(str(href).strip())

    if entry.get("id"):
        candidates.append(str(entry.get("id")).strip())

    for cand in candidates:
        if is_valid_http_url(cand):
            return cand

    return fallback_url


def parse_entry_date(entry):
    parsed = entry.get("published_parsed") or entry.get("updated_parsed")
    if not parsed:
        return None
    return datetime(*parsed[:6], tzinfo=timezone.utc)


def summarize_with_llm(source_name: str, title: str, show_notes: str) -> dict:
    prompt = f"""
你是一位专业的科技与投资研究编辑。请根据以下播客/文章的标题和 Show Notes（无需音频），用中文提炼结构化信息。
如果 Show Notes 中没有提及嘉宾，guest_background 请填“单人主讲 / 机构研究团队”或基于主持人简述。

来源：{source_name}
原标题：{title}
Show Notes：
{show_notes}
"""
    schema = {
        "type": "OBJECT",
        "properties": {
            "title_zh": {"type": "STRING", "description": "准确流畅的中文标题"},
            "guest_name": {"type": "STRING", "description": "嘉宾姓名，无嘉宾则填主持人或机构名"},
            "guest_background": {"type": "STRING", "description": "1-2句话说明嘉宾的核心头衔、履历或代表作"},
            "summary_points": {
                "type": "ARRAY",
                "items": {"type": "STRING"},
                "description": "3到4条核心要点，每条30-60字，直击观点与结论，避免空话"
            },
            "tags": {
                "type": "ARRAY",
                "items": {"type": "STRING"},
                "description": "2-3个中文主题标签"
            }
        },
        "required": ["title_zh", "guest_name", "guest_background", "summary_points", "tags"]
    }

    resp = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=schema,
            temperature=0.2,
        ),
    )
    return json.loads(resp.text)


def load_json(path: Path, default):
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return default


def main():
    sources = load_json(SOURCES_FILE, [])
    source_fallback_map = {}
    for src in sources:
        fb = src.get("site_url") or src.get("rss") or ""
        source_fallback_map[src["id"]] = fb.strip() if is_valid_http_url(fb) else ""

    existing_feed = load_json(FEED_FILE, {"updated_at": "", "items": []})
    # Remove initial demo items once real run starts
    existing_items = [
        item for item in existing_feed.get("items", [])
        if not str(item.get("id", "")).startswith("demo-")
    ]

    # Repair any historical non-HTTP links (e.g. raw UUIDs causing 404 on GitHub Pages)
    for item in existing_items:
        cur_link = str(item.get("link") or "").strip()
        if not is_valid_http_url(cur_link):
            fb = source_fallback_map.get(item.get("source_id", ""), "")
            if fb:
                item["link"] = fb

    seen_links = {item["link"] for item in existing_items if item.get("link")}

    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(days=LOOKBACK_DAYS)

    new_items = []
    status_list = []

    for src in sources:
        if src.get("mode") == "archive" or not src.get("rss"):
            status_list.append({
                "id": src["id"],
                "name": src["name"],
                "category": src["category"],
                "status": "archive",
                "message": "历史归档 · 不轮询",
                "indexed_count": 0,
                "site_url": src.get("site_url", ""),
                "description": src.get("description", "")
            })
            continue

        fallback_url = source_fallback_map.get(src["id"], "")

        try:
            resp = requests.get(
                src["rss"],
                headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"},
                timeout=20
            )
            resp.raise_for_status()
            parsed = feedparser.parse(resp.content)

            for entry in parsed.entries[:10]:
                pub_dt = parse_entry_date(entry)
                if not pub_dt or pub_dt < cutoff:
                    continue

                link = resolve_entry_link(entry, fallback_url)
                title = entry.get("title", "").strip()
                if not link or link in seen_links:
                    continue

                if any(kw.lower() in title.lower() for kw in src.get("exclude_keywords", [])):
                    continue

                raw_desc = (
                    entry.get("content", [{}])[0].get("value")
                    or entry.get("summary")
                    or entry.get("description")
                    or ""
                )
                clean_desc = clean_html(raw_desc)
                if len(clean_desc) < 40:
                    clean_desc = f"标题：{title}（源 RSS 未提供详细 Show Notes）"

                print(f"[AI 提炼] {src['name']} - {title}")
                ai_data = summarize_with_llm(src["name"], title, clean_desc)

                new_items.append({
                    "id": f"{src['id']}-{int(pub_dt.timestamp())}",
                    "source_id": src["id"],
                    "source_name": src["name"],
                    "category": src["category"],
                    "type": src["type"],
                    "published_at": pub_dt.strftime("%Y-%m-%d"),
                    "title_en": title,
                    "title_zh": ai_data["title_zh"],
                    "guest_name": ai_data["guest_name"],
                    "guest_background": ai_data["guest_background"],
                    "summary_points": ai_data["summary_points"],
                    "tags": ai_data["tags"],
                    "link": link
                })
                seen_links.add(link)

            total_for_source = sum(
                1 for x in (new_items + existing_items) if x["source_id"] == src["id"]
            )
            status_list.append({
                "id": src["id"],
                "name": src["name"],
                "category": src["category"],
                "status": "ok",
                "message": (
                    f"已接入 · 已索引 {total_for_source} 篇/期"
                    if total_for_source > 0
                    else "已接入 · 暂无范围内新内容"
                ),
                "indexed_count": total_for_source,
                "site_url": src.get("site_url", ""),
                "description": src.get("description", "")
            })

        except Exception as e:
            print(f"[抓取失败] {src['name']}: {e}")
            status_list.append({
                "id": src["id"],
                "name": src["name"],
                "category": src["category"],
                "status": "error",
                "message": "已配置 · 本次连接失败",
                "indexed_count": 0,
                "site_url": src.get("site_url", ""),
                "description": src.get("description", "")
            })

    merged = sorted(
        new_items + existing_items,
        key=lambda x: x["published_at"],
        reverse=True
    )[:MAX_ITEMS_TO_KEEP]

    FEED_FILE.parent.mkdir(parents=True, exist_ok=True)
    FEED_FILE.write_text(
        json.dumps(
            {
                "updated_at": now.astimezone(timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M"),
                "items": merged
            },
            ensure_ascii=False,
            indent=2
        ),
        encoding="utf-8"
    )
    STATUS_FILE.write_text(
        json.dumps(status_list, ensure_ascii=False, indent=2),
        encoding="utf-8"
    )
    print(f"完成：新增 {len(new_items)} 条，当前总计 {len(merged)} 条。")


if __name__ == "__main__":
    main()
