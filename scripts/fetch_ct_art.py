# -*- coding: utf-8 -*-
"""
가톨릭신문 연재 「신앙 속 예술, 예술 속 신앙」(list/119) 목록을 모두 모아
data/ct_art.json 으로 저장한다.

교회 음악·전례극·성가에 담긴 신앙 이야기를 한 주에 한 편씩 싣는 연재다.
홈의 '가톨릭신문 기사' 카드가 기획특집과 하루씩 번갈아 이 연재를 한 편씩 보여 준다.
무엇을 보여 줄지는 화면(index.html)이 한국 날짜로 정하고, 여기서는 목록만 만든다.

목록 페이지 구조는 기획특집(list/108)과 같아 scripts/fetch_ct_feature.py 의 정규식을 함께 쓴다.
한 쪽에 10편씩이고 ?page=2, 3 … 으로 지난 글을 넘겨 본다.
제목·주소·발행일·사진만 가져온다. 본문은 저작권 때문에 옮겨 담지 않고 원문 링크로 넘긴다.

GitHub Actions(update-ct-feature.yml)에서 기획특집과 함께 하루 한 번 실행된다.
"""

import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path

import requests

from fetch_ct_feature import (BASE, BOX_RE, DATE_RE, HEADERS, IMG_RE, KST, LIST_RE, SIDEBAR_RE,
                              TITLE_RE, absolute, strip_tags)

LIST_URL = BASE + "/list/119"          # 연재 > 신앙 속 예술, 예술 속 신앙
MAX_PAGES = 30                         # 한 해 50편쯤이라 넉넉히 잡은 상한
OUT = Path(__file__).resolve().parent.parent / "data" / "ct_art.json"

# 제목 앞의 연재 머리말 — 한 편은 '[예술 속 신앙, 신앙 속 예술]'로 앞뒤가 바뀌어 있다
PREFIX_RE = re.compile(r"^\[\s*(?:신앙 속 예술,\s*예술 속 신앙|예술 속 신앙,\s*신앙 속 예술)\s*\]\s*")


def parse_page(page_html: str) -> list:
    """한 쪽의 기사 항목들을 순서대로(최신순) 뽑는다. 목록 영역이 없으면(마지막 쪽 다음) 빈 목록."""
    m = LIST_RE.search(page_html)
    if not m:
        return []
    side = SIDEBAR_RE.search(page_html, m.end())   # 오른쪽 사이드바의 다른 연재 기사는 뺀다
    seg = page_html[m.start():side.start() if side else len(page_html)]
    starts = [b.start() for b in BOX_RE.finditer(seg)] + [len(seg)]
    items = []
    for i in range(len(starts) - 1):
        box = seg[starts[i]:starts[i + 1]]
        t = TITLE_RE.search(box)
        if not t:
            continue
        title = PREFIX_RE.sub("", strip_tags(t.group(2)))
        if not title:
            continue
        d = DATE_RE.search(box)
        img = IMG_RE.search(box)
        items.append({
            "title": title,
            "url": absolute(t.group(1)),
            "date": d.group(1) if d else "",
            "image": absolute(img.group(1)) if img else "",
        })
    return items


def fetch_page(page: int) -> str:
    r = requests.get(LIST_URL, params={"page": page} if page > 1 else None, headers=HEADERS, timeout=30)
    r.raise_for_status()
    if not r.encoding or r.encoding.lower() == "iso-8859-1":
        r.encoding = r.apparent_encoding or "utf-8"
    return r.text


def main() -> int:
    found, seen = [], set()
    try:
        for page in range(1, MAX_PAGES + 1):
            items = [it for it in parse_page(fetch_page(page)) if it["url"] not in seen]
            if not items:       # 마지막 쪽을 지났다 (없는 쪽은 첫 쪽을 되풀이하기도 한다)
                break
            for it in items:
                seen.add(it["url"])
            found.extend(items)
            time.sleep(0.5)
    except Exception as e:
        # 첫 쪽부터 못 읽으면 기존 파일을 그대로 둔다. 중간 쪽에서 멈추면 읽은 데까지 기존 목록과 합친다.
        print("ct_art fetch/parse failed:", e, file=sys.stderr)
        if not found:
            return 1

    # 한 번에 다 못 읽은 날에도 지난 글이 빠지지 않게 기존 목록과 합친다 (주소가 같으면 새로 읽은 쪽)
    old = []
    if OUT.exists():
        try:
            old = json.loads(OUT.read_text(encoding="utf-8")).get("items", [])
        except ValueError:
            old = []
    merged = {it["url"]: it for it in old}
    merged.update({it["url"]: it for it in found})
    items = sorted(merged.values(), key=lambda it: (it["date"], it["url"]), reverse=True)

    data = {
        "updated": datetime.now(KST).strftime("%Y-%m-%d %H:%M"),
        "source": LIST_URL,
        "title": "신앙 속 예술, 예술 속 신앙",
        "count": len(items),
        "items": items,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")

    print("saved:", OUT, f"({len(items)}편, 이번에 읽은 것 {len(found)}편)")
    for it in items[:5]:
        print("  ", it["date"], it["title"][:40])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
