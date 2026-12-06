# -*- coding: utf-8 -*-
"""
유튜브 '미니다큐 가톨릭발전소' 재생목록에서 영상 제목·id를 모아
data/catholic_factory.json 으로 저장한다.

배경
----
이 채널은 순교자 성월(9월)·사순시기·대림시기에 맞춰 그 시기 전용
영상(제목에 '[순교자 성월]', '[사순시기 묵상]', '[대림시기 묵상]' 등으로
표시됨)을 올려 둔다. 화면(index.html)에서 카드 하나로 이 영상들을
보여 줄 때, 지금이 어느 전례 시기인지에 따라 그 시기에 맞는 영상을
우선 보여 주고 싶어서, 제목에 적힌 시기 표시로 미리 분류해 둔다.

분류는 여기서 하고, '그중 오늘은 어떤 영상을 보여 줄지'는 화면
(index.html) 쪽에서 한국 날짜를 기준으로 고른다 (가톨릭신문
기획특집·오늘의 떼제 음악 카드와 같은 방식).

GitHub Actions에서 주기적으로 실행됨.
"""

import json
import re
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

BASE = "https://www.youtube.com"
PLAYLIST_ID = "PL3MR_mHrWxazXvh82RdqRF774UdygRE0q"
PLAYLIST_URL = f"{BASE}/playlist?list={PLAYLIST_ID}"

KST = ZoneInfo("Asia/Seoul")
OUT = Path(__file__).resolve().parent.parent / "data" / "catholic_factory.json"

HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                   "AppleWebKit/537.36 (KHTML, like Gecko) "
                   "Chrome/126.0 Safari/537.36"),
    "Accept-Language": "ko-KR,ko;q=0.9",
}

INITIAL_DATA_RE = re.compile(r"var ytInitialData = (\{.*?\});</script>", re.S)

# 제목에 적힌 시기 표시로 분류한다. 예: '[순교자 성월 묵상] ...', '[사순시기 묵상] ...'
MARTYRS_RE = re.compile(r"순교자\s*성월")
LENT_RE = re.compile(r"사순\s*시기")
ADVENT_RE = re.compile(r"대림\s*시기")

# 재생목록에는 대림 시기 영상이 2편뿐이라 대림 동안 같은 영상이 번갈아 나왔다.
# 같은 채널(천주교 서울대교구 사목국)의 다른 대림 묵상 영상과 다른 가톨릭 채널의 짧은 대림 묵상을
# 대림 묶음에 더한다 (videoId, 카드에 보일 제목). 해마다 같은 내용으로 쓸 수 있는 영상만 골랐다.
EXTRA_ADVENT = [
    ("WmJ6IvBS1rg", "[대림 묵상 1] \"나는 나자렛의 작은 여인, 마리아입니다\" / 서울대교구 사목국"),
    ("FdwuNFRStf0", "[대림 묵상 2] \"나는 의로운 사람, 요셉입니다\" / 서울대교구 사목국"),
    ("0opm8MlJnwQ", "[대림 묵상 3] \"나는 양들을 돌보는 목동입니다\" / 서울대교구 사목국"),
    ("v94_C_J9jsc", "[대림 묵상 4] \"나는 메시아를 기다려온 베들레헴입니다\" / 서울대교구 사목국"),
    ("fmP7--YlE5E", "[대림 묵상] 네 번째 동방 박사 '알타반' / 서울대교구 사목국"),
    ("EUcCh19E9Zg", "[대림시기 묵상] '겸손'에 관한 50가지 질문 — 메리 델 발 추기경의 '겸손의 기도' / 서울대교구 사목국"),
    ("qAbRV95Vyvs", "판공성사를 위한 참회기도 묵상 — 하느님을 향한 세 가지 성찰 / 서울대교구 사목국"),
    ("56PtPr0UoDg", "[대림 제1주] 양승국 신부와 함께하는 대림 묵상 '아래로 좀 내려가 볼까요?' / 가톨릭신문"),
    ("QHIWgamqmQI", "대림 특강 — 주 예수 그리스도를 입으십시오 (황인수 이냐시오 신부) / 가톨릭신문"),
    ("KN0XAXQn2L0", "[프란치스코의 권고와 함께하는 대림 묵상] 아무도 교만하지 말고 주님의 십자가를 자랑할 것입니다 / 작은형제회"),
    ("UqCVi1tWjjg", "[프란치스코의 권고와 함께하는 대림 묵상] 악습을 몰아내는 덕 / 작은형제회"),
    ("PGLZIIkHYPg", "[프란치스코의 권고와 함께하는 대림 묵상] 선을 잃지 않도록 감춥시다 / 작은형제회"),
    ("nDoPMfX6Cro", "의로운 사람, 요셉의 꿈 — 대림 시기 묵상 3분 뮤지컬 / 피앗스튜디오"),
    ("dZsAyMDJA1A", "마니피캇: 소녀 마리아의 노래 — 대림 시기 묵상 3분 뮤지컬 / 피앗스튜디오"),
    ("XARHlDFMX1s", "대림초의 의미 — 가톨릭은 상식이지! / cpbc"),
    ("UopvDiAITsU", "대림 시기 묵상 1주차 — 집에서, 직장에서 묵상하는 나만의 성탄 / 가톨릭북"),
    ("I3V-rAqfNm8", "대림 시기 묵상 4주차 — 집에서, 직장에서 묵상하는 나만의 성탄 / 가톨릭북"),
]


def find_lockups(data, content_type: str) -> list:
    """ytInitialData 트리에서 원하는 종류(영상)의 lockupViewModel 을 모은다."""
    out = []

    def walk(node):
        if isinstance(node, dict):
            lv = node.get("lockupViewModel")
            if isinstance(lv, dict) and lv.get("contentType") == content_type:
                out.append(lv)
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(data)
    return out


def classify(title: str) -> str:
    if MARTYRS_RE.search(title):
        return "martyrs"
    if LENT_RE.search(title):
        return "lent"
    if ADVENT_RE.search(title):
        return "advent"
    return "general"


def fetch_playlist() -> list:
    r = requests.get(PLAYLIST_URL, headers=HEADERS, timeout=30)
    r.raise_for_status()
    m = INITIAL_DATA_RE.search(r.text)
    if not m:
        raise ValueError("ytInitialData를 찾지 못함")
    data = json.loads(m.group(1))

    items = []
    for lv in find_lockups(data, "LOCKUP_CONTENT_TYPE_VIDEO"):
        video_id = lv.get("contentId")
        title = lv.get("metadata", {}).get("lockupMetadataViewModel", {}) \
                   .get("title", {}).get("content", "").strip()
        if not video_id or not title:
            continue
        items.append({
            "title": title,
            "videoId": video_id,
            "url": f"https://www.youtube.com/watch?v={video_id}",
            "group": classify(title),
        })
    return items


def main() -> int:
    try:
        items = fetch_playlist()
        if not items:
            raise ValueError("영상을 하나도 찾지 못했습니다.")
    except Exception as e:
        print("catholic_factory fetch/parse failed:", e, file=sys.stderr)
        return 1

    groups = {"martyrs": [], "lent": [], "advent": [], "general": []}
    for it in items:
        groups[it["group"]].append({"title": it["title"], "videoId": it["videoId"], "url": it["url"]})
    have = {it["videoId"] for it in groups["advent"]}
    for vid, title in EXTRA_ADVENT:
        if vid not in have:
            groups["advent"].append({"title": title, "videoId": vid,
                                     "url": f"https://www.youtube.com/watch?v={vid}"})

    data = {
        "updated": datetime.now(KST).strftime("%Y-%m-%d %H:%M"),
        "source": PLAYLIST_URL,
        "count": len(items),
        "groups": groups,
    }

    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")

    print("saved:", OUT)
    for key in ("martyrs", "lent", "advent", "general"):
        print(f"  {key}: {len(groups[key])}개")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
