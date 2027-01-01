# -*- coding: utf-8 -*-
"""
data/pope_intentions.json 을 채우고 갱신한다.
- 첫째 출처: 한국천주교주교회의 「교황님의 기도지향」(cbck.or.kr/pope/prayer/연도, robots.txt 에서 허용한 경로).
- 둘째 출처: 교황 기도 네트워크(www.popesprayer.va)에 해마다 올라오는 한국어 PDF 「YYYY년 교황님 기도지향」.
  주교회의에 아직 없을 때만 쓰고 "src": "popesprayer" 로 표시해 두었다가, 주교회의 것이 올라오면 그 번역으로 바꾼다.
  (예전 출처였던 thepopevideo.org 는 2026년 말 이 사이트로 합쳐져 더는 연도별 목록이 없다.)
- 그 밖에 이미 채워진 항목은 절대 덮어쓰지 않는다 (수동으로 다듬은 값이 있어도 안전).
- 올해와 내년을 확인하므로, 다음 해 자료가 언제 올라오든 자동으로 들어온다.

`--check` 를 붙이면 받지 않고, 이번 달과 다음 달 지향이 있는지만 확인해 없으면 실패(1)로 끝낸다.
새해 자료가 빠진 것을 카드가 사라진 뒤에야 알게 되는 일을 막는다.
"""

import html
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
CBCK_URL = "https://cbck.or.kr/pope/prayer/{year}"
MEDIA_API = "https://www.popesprayer.va/wp-json/wp/v2/media"


def load_existing():
    if OUT.exists():
        with open(OUT, encoding="utf-8") as f:
            return json.load(f)
    return {}


def from_cbck(year):
    """주교회의 페이지에서 {달: {title, body}} 를 뽑는다. 아직 등록 전이면 빈 dict."""
    r = requests.get(CBCK_URL.format(year=year), headers=HEADERS, timeout=30)
    r.raise_for_status()
    r.encoding = "utf-8"
    if "교황님의 기도지향" not in r.text or not re.search(rf'class="year">\s*{year}\b', r.text):
        raise ValueError("페이지 형식이 다릅니다")
    if "등록된 기도 지향 내역이 없습니다" in r.text:
        return {}
    out = {}
    for block in r.text.split('<div class="bs-callout">')[1:]:
        m = re.search(r'class="highlight[^"]*">\s*(\d{1,2})\s*월\s*<.*?<h4>(.*?)</h4>.*?class="tagcloud">\s*<a[^>]*>(.*?)</a>',
                      block, re.S)
        if not m:
            raise ValueError("달 형식이 다릅니다: " + re.sub(r"\s+", " ", block)[:80])
        body, title = (re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", x))).strip() for x in m.group(2, 3))
        # 제목은 '…을 위하여 기도합시다' 꼴이라 본문과 겹치는 끝말을 뺀다.
        title = re.sub(r"\s*기도합시다\.?$", "", title)
        if title and body:
            out[int(m[1])] = {"title": title, "body": body}
    return out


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


def from_network(year):
    """교황 기도 네트워크의 한국어 PDF 에서 뽑는다. 아직 올라오기 전이면 빈 dict."""
    from pypdf import PdfReader
    error = None
    for url in find_pdfs(year):
        try:
            r = requests.get(url, headers=HEADERS, timeout=60)
            r.raise_for_status()
            text = "\n".join(p.extract_text() for p in PdfReader(io.BytesIO(r.content)).pages)
            return {m: {**x, "src": "popesprayer"} for m, x in parse_text(text, year).items()}
        except Exception as e:
            error = e
    if error:
        raise error
    return {}


def try_fill_year(data, year):
    """해당 연도의 비어 있는 달들을 채운다."""
    months = dict(data.get(str(year), {}))
    before = json.dumps(months, ensure_ascii=False, sort_keys=True)
    for name, fetch in (("주교회의", from_cbck), ("교황 기도 네트워크", from_network)):
        # 주교회의 번역은 빈 달과 둘째 출처로 채워 둔 달에, 둘째 출처는 빈 달에만 넣는다.
        want = [m for m in range(1, 13) if str(m) not in months
                or (fetch is from_cbck and months[str(m)].get("src") == "popesprayer")]
        if not want:
            continue
        try:
            found = fetch(year)
        except Exception as e:
            print(f"[{year}] {name} 조회 실패:", repr(e), file=sys.stderr)
            continue
        print(f"[{year}] {name}: {len(found)}개월 게시됨")
        for m in want:
            if m in found:
                months[str(m)] = found[m]
                print(f"  [{year}-{m}] 저장됨: {found[m]['title']}")
    if json.dumps(months, ensure_ascii=False, sort_keys=True) == before:
        return False
    data[str(year)] = {k: months[k] for k in sorted(months, key=int)}
    return True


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
