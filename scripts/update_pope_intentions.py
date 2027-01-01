# -*- coding: utf-8 -*-
"""
data/pope_intentions.json 을 채우고 갱신한다.
- 교황 기도 네트워크 공식 사이트(www.popesprayer.va)에 해마다 올라오는 한국어 PDF
  「YYYY년 교황님 기도지향」에서, 아직 데이터가 없는 달을 채운다.
  (예전 출처였던 thepopevideo.org 는 2026년 말 이 사이트로 합쳐져 더는 연도별 목록이 없다.)
- 이미 채워진 항목은 절대 덮어쓰지 않는다 (수동으로 다듬은 값이 있어도 안전).
- CBCK 공식 사이트(cbck.or.kr)는 로봇 접근을 막아두고 있어 사용하지 않는다.

`--check` 를 붙이면 받지 않고, 이번 달과 다음 달 지향이 있는지만 확인해 없으면 실패(1)로 끝낸다.
새해 자료가 빠진 것을 카드가 사라진 뒤에야 알게 되는 일을 막는다.
"""

import io
import json
import re
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                   "AppleWebKit/537.36 (KHTML, like Gecko) "
                   "Chrome/126.0 Safari/537.36"),
    "Accept-Language": "ko-KR,ko;q=0.9",
}

KST = ZoneInfo("Asia/Seoul")
OUT = Path(__file__).resolve().parent.parent / "data" / "pope_intentions.json"
MEDIA_API = "https://www.popesprayer.va/wp-json/wp/v2/media"


def load_existing():
    if OUT.exists():
        with open(OUT, encoding="utf-8") as f:
            return json.load(f)
    return {}


def find_pdfs(year):
    """그해 한국어 기도지향 PDF 주소를 최근에 올라온 것부터 돌려준다 (파일 이름 예: KO-2027-Popes-prayer-intention.pdf)."""
    r = requests.get(MEDIA_API, headers=HEADERS, timeout=30, params={
        "search": f"KO {year}", "media_type": "application", "per_page": 50, "_fields": "date,source_url"})
    r.raise_for_status()
    found = []
    for x in r.json():
        name = x["source_url"].rsplit("/", 1)[-1]
        if re.match(r"(?i)KOR?[-_ ]", name) and str(year) in name and name.lower().endswith(".pdf"):
            found.append((x["date"], x["source_url"]))
    return [u for _, u in sorted(found, reverse=True)]


def parse_text(text, year):
    """PDF 글에서 {달: {title, body}} 를 뽑는다. 달 제목('1월') 다음 줄이 제목, 그 뒤가 기도문이다."""
    if not re.search(rf"{year}\s*년", text):
        raise ValueError(f"{year}년 문서가 아닙니다")
    months, cur = {}, None
    for line in text.splitlines():
        m = re.fullmatch(r"\s*(\d{1,2})\s*월\s*", line)
        if m and 1 <= int(m[1]) <= 12:
            cur = months.setdefault(int(m[1]), [])
        elif cur is not None and line.strip():
            cur.append(line)
    out = {}
    for month, lines in months.items():
        # 낱말 가운데서 줄이 바뀐 곳은 줄 끝에 빈칸이 없고, 낱말 사이면 빈칸이 남아 있어 그대로 이으면 된다.
        title = lines[0].strip() if lines else ""
        body = re.sub(r"\s+", " ", "".join(lines[1:])).strip()
        if not title or not body.endswith("기도합시다."):
            raise ValueError(f"{month}월 형식이 다릅니다: {title!r} / {body[:60]!r}")
        out[month] = {"title": title, "body": body}
    return out


def try_fill_year(data, year):
    """해당 연도의 비어 있는 달들을 채운다."""
    year_data = data.get(str(year), {})
    missing = [m for m in range(1, 13) if str(m) not in year_data]
    if not missing:
        print(f"[{year}] 이미 12개월 모두 채워져 있어 건너뜀")
        return False

    from pypdf import PdfReader
    try:
        urls = find_pdfs(year)
    except Exception as e:
        print(f"[{year}] 목록 조회 실패:", repr(e), file=sys.stderr)
        return False
    if not urls:
        print(f"[{year}] 한국어 문서가 아직 올라오지 않음")
        return False

    for url in urls:
        try:
            r = requests.get(url, headers=HEADERS, timeout=60)
            r.raise_for_status()
            text = "\n".join(p.extract_text() for p in PdfReader(io.BytesIO(r.content)).pages)
            months = parse_text(text, year)
        except Exception as e:
            print(f"[{year}] 문서를 읽지 못함 {url}:", repr(e), file=sys.stderr)
            continue
        new = [m for m in missing if m in months]
        if new:
            for m in new:
                year_data[str(m)] = months[m]
                print(f"  [{year}-{m}] 저장됨: {months[m]['title']}")
            data[str(year)] = {k: year_data[k] for k in sorted(year_data, key=int)}
            return True
    return False


def check(data, now):
    """이번 달과 다음 달 지향이 있으면 0, 없으면 1."""
    nxt = (now.year + now.month // 12, now.month % 12 + 1)
    lost = [f"{y}년 {m}월" for y, m in ((now.year, now.month), nxt) if not data.get(str(y), {}).get(str(m))]
    if lost:
        print("교황님 기도지향이 없습니다:", ", ".join(lost), file=sys.stderr)
        return 1
    print("이번 달과 다음 달 기도지향이 있습니다.")
    return 0


def main():
    now = datetime.now(KST)
    data = load_existing()
    if "--check" in sys.argv[1:]:
        return check(data, now)

    # 올해와 내년 모두 확인 — 다음 해 자료가 언제 올라오든 자동으로 채워진다.
    changed = [try_fill_year(data, year) for year in (now.year, now.year + 1)]
    if not any(changed):
        print("변경 사항 없음.")
        return 0

    OUT.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print(f"저장 완료 -> {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
