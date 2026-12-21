# -*- coding: utf-8 -*-
"""
'오늘의 한 장' 성경 본문을 주교회의 성경(bible.cbck.or.kr/Knb)에서 받아
data/bible_today.json 으로 저장한다. bible_read.html 이 이 본문을 보여 주고
기기의 음성(TTS)으로 읽어 준다.

날짜 → 장 계산은 index.html 성경 카드와 같다: 2026-11-02(KST)이 창세기 1장이고
하루 한 장씩 요한 묵시록 22장까지 간 뒤 다시 처음으로 돈다.
지난 7일(다시 읽기)·오늘·앞으로 7일(내일 미리 읽기, 이번 주 7장 한꺼번에 읽기) 열다섯 장을 받는다.
앞으로 7일이면 일요일 저녁에도 다음 주 월~일이 다 있다. 2026-11-02 이전 날짜는 없으므로 처음 며칠은 그보다 적다.

장 화면 구조 (서버에서 그려 내려오는 HTML)
------------------------------------------
  <div id="bibleContents" ...>
    <h3><p>천지 창조<sup class="annotation">1)</sup></p></h3>      ← 소제목
    <span class="highlight">1</span> ...
    <div class="text-justify"><p>한처음에 ...<sup ...>2)</sup></p></div>  ← 절
  ...
  <!-- 성경 Menu -->

읽어주기 음성 (--audio)
-----------------------
기기에 음성 합성(TTS)이 없는 폰(일부 앱 안 브라우저 등)을 위해, 장마다 mp3 를 미리 만든다.
edge-tts 한국어 음성(3일마다 현수·선희·인준 차례로)으로 장 제목·소제목·본문을 합성해 이어 붙이고, 각 부분이
시작하는 시각(marks)을 함께 적어 둔다 — 화면이 읽는 절을 따라가고, 절을 누르면 그리로 간다.
본문은 절마다 끊어 합성하지 않고, 소제목 사이의 절들을 한 번에 이어 합성한다(speech_runs). 절마다 따로 만들면
문장이 다음 절로 이어질 때도(…보고, / 하인들을 불러…) 억양이 끝맺음으로 떨어지고 1.4초씩 쉬어 어색했다.
절이 시작하는 시각은 합성기가 알려 주는 낱말 경계(WordBoundary)를 본문 글자와 맞춰 찾는다.
시처럼 행을 바꾼 본문은 행 끝에 쉼표를 넣어 행마다 잠깐 쉬게 한다(say_text).
edge-tts 출력은 고정 48kbps(CBR) mp3 라 바이트 수로 길이를 바로 계산한다.
따옴표(“ ” ‘ ’ ′)는 소리로 읽지 않는다 — 현수(다국어) 음성은 닫는 따옴표가 붙으면 끝맺음 억양이 흐트러진다
(“…있겠습니까?”의 끝이 올라가지 않는 등). 따옴표 안의 말(대화)은 서술과 따로 합성해 제 문장 억양으로
읽고, 조금 높고 빠른 말투로 이어 붙인다(speech_chunks). 대화가 여러 절에 걸쳐도 이어서 대화로 읽는다.
Google 음성 (GOOGLE_TTS_API_KEY 가 있을 때)
· Chirp 3 HD 한국어 음성(부드러운 남성 · 차분한 남성을 하루씩 번갈아)으로 절마다 합성해(g_groups), 앞뒤 무음을 덜어 낸 뒤 정한 길이의
  쉼(문장 끝 · 쉼표로 이어지는 절 · 소제목 앞뒤)을 넣어 이어 붙인다. 절마다 따로 만들므로 절 시작 시각이 정확하다.
· 24kHz PCM 으로 받아 lameenc 로 64kbps mp3 를 만든다. 키가 틀렸거나 합성이 안 되면 edge-tts 로 만든다.
mp3 는 main 을 키우지 않도록 'bible-audio' 브랜치에 받은 날짜의 파일만 커밋 하나로
덮어써 올리고(워크플로), jsDelivr(커밋 고정 주소, audio/mpeg)로 재생한다.
이미 만든 날의 음성은 지난 JSON 의 주소에서 내려받아 다시 쓰고, 못 받으면 새로 만든다.
GitHub Release 파일은 늘 application/octet-stream 으로 내려와 아이폰에서 못 틀 수 있어 쓰지 않는다.
"""

import asyncio
import html
import base64
import io
import json
import os
import re
import sys
import time
import wave
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

BASE = "https://bible.cbck.or.kr/Knb"
KST = ZoneInfo("Asia/Seoul")
EPOCH = date(2026, 11, 2)
OUT = Path(__file__).resolve().parent.parent / "data" / "bible_today.json"
AUDIO_DIR = Path(__file__).resolve().parent.parent / "build" / "bible_audio"
# 한국어 음성 셋을 3일마다 돌아가며 쓴다 (2026-11-02부터 현수 → 선희 → 인준 → 현수 …).
VOICES = [("ko-KR-HyunsuMultilingualNeural", "현수"), ("ko-KR-SunHiNeural", "선희"), ("ko-KR-InJoonNeural", "인준")]
VOICE_DAYS = 3


def voice_for(d: date, google: bool = False):
    v, days = (G_VOICES, G_VOICE_DAYS) if google else (VOICES, VOICE_DAYS)
    return v[(d - EPOCH).days // days % len(v)]
BYTES_PER_SEC = 48000 / 8   # edge-tts 기본 출력: audio-24khz-48kbitrate-mono-mp3
# JSON 의 audio 형식 표시. 음성 만드는 방식(목소리·저장 위치 등)을 바꾸면 올린다.
# 6: 낭독처럼 자연스럽게 — 조금 느린 속도, 절·소제목·장 제목 뒤에 쉼(무음)을 넣는다.
# 7: 따옴표를 읽지 않고, 따옴표 안의 대화를 따로 합성해 대화 말투로 읽는다.
# 8: 대화 목소리를 조금 더 높게 (+5Hz → +10Hz, 서술보다 6~7% 높다).
# 9: 절마다 끊지 않고 소제목 사이 본문을 이어 읽는다. 시의 행 끝에서 잠깐 쉰다.
AUDIO_VER = 9
# 성경 낭독은 뉴스보다 천천히 읽는 편이 자연스럽다.
TTS_RATE = "-8%"
# 장 제목 · 소제목을 읽은 뒤 쉬는 시간(초)
PAUSE_TITLE, PAUSE_HEADING = 1.0, 0.8
# 따옴표 안의 말(대화)은 서술보다 조금 빠르고 높게 — 낭독자가 인물의 말을 살려 읽듯이.
DLG_RATE, DLG_PITCH = "-4%", "+10Hz"
# 한 절 안에서 서술과 대화가 바뀌는 곳에 더하는 쉼(초). 앞 조각의 끝 무음은 잘라 내는데, 조각마다 앞뒤에
# 0.2초쯤 무음이 남아 있어 실제 쉼은 0.5초 남짓이 된다 (따옴표를 그대로 읽힐 때의 쉼과 비슷하다).
PAUSE_SWITCH = 0.1
# 덩어리(이어 읽은 본문)가 끝나는 곳에서 끝 무음을 덜어 낸 뒤 더하는 쉼(초).
# 문장이 끝난 절 뒤 · 문장이 다음 절로 이어지는 절 뒤 · 소제목이나 장 끝 앞.
# 실제 쉼은 조각 앞뒤에 남는 무음(0.4초쯤)이 더해져, 한 덩어리 안에서 합성기가 쉬는 길이(문장 끝 1.1초쯤,
# 쉼표 0.4초쯤)와 비슷해진다.
GAP_SENTENCE, GAP_CLAUSE, GAP_SECTION = 0.6, 0.1, 1.0
# 한 번에 합성할 본문 길이(글자). 넘으면 절 경계에서 끊는다 (edge-tts 는 4096바이트마다 나눠 보내므로 그보다 짧게).
MAX_RUN_CHARS = 900
FRAME_SEC, FRAME_BYTES = 0.024, 144   # 24kHz·48kbps MPEG-2 Layer III 프레임 하나

# ── Google Cloud Text-to-Speech (Chirp 3 HD) ──────────────────────────────────────────
# 저장소 비밀값 GOOGLE_TTS_API_KEY 가 있으면 Google 의 Chirp 3 HD 한국어 음성으로 녹음한다
# (없거나 시험 합성이 실패하면 위의 edge-tts 로 만든다).
GOOGLE_KEY = os.environ.get("GOOGLE_TTS_API_KEY", "").strip()
G_URL = "https://texttospeech.googleapis.com/v1/text:synthesize"
# 세 목소리(차분한 남성 Charon · 따뜻한 여성 Sulafat · 부드러운 남성 Alnilam)를 들어 보고 따뜻한 여성으로 했다가
# 남자 목소리 둘을 하루씩 번갈아 쓴다 (2026-11-02 부드러운 남성 → 다음 날 차분한 남성 → …).
G_VOICES = [("ko-KR-Chirp3-HD-Alnilam", "부드러운 남성"), ("ko-KR-Chirp3-HD-Charon", "차분한 남성")]
G_VOICE_DAYS = 1
G_AUDIO_VER = 16      # 10: Google Chirp 3 HD 로 문장마다 합성해 이어 붙인다. 11: 여러 절에 걸친 문장의 절 시작 찾기 개선. 12: 30% 느리게. 13: 절마다 따로 합성. 14: 조금 빠르게(0.75). 15: 절 첫머리 숨소리 줄이기. 16: 조금 빠르게(0.85)
G_RATE = 0.85         # 말 빠르기 (1 = 보통). 0.95 빠름 · 0.65 느림 · 0.75 조금 느림 → 0.85. 합성기가 받지 않으면 빼고 다시 보낸다.
G_SR, G_KBPS = 24000, 64
# 쉼(초): 장 제목 뒤 · 소제목 뒤 · 소제목이나 장 끝 앞 · 문장 끝 · 문장이 다음 절로 이어질 때(덩어리를 끊은 곳)
G_PAUSE_TITLE, G_PAUSE_HEADING, G_PAUSE_SECTION = 1.0, 0.8, 1.2
G_PAUSE_SENTENCE, G_PAUSE_CLAUSE = 0.55, 0.25
G_MAX_CHARS = 500     # 한 번에 합성할 글 길이 상한 (요청 하나는 5000바이트까지)
# 문장이 다음 절로 이어질 때 두 절을 한 번에 합성할까. Chirp 3 HD 는 절이 바뀌는 곳에서 거의 쉬지 않아
# 소리로는 둘째 절 시작을 못 찾았다(15장에 13곳 어긋남). 절마다 따로 합성하면 절 시작이 정확하고,
# 쉼표로 끝난 절은 합성기가 이어지는 억양으로 읽는다.
G_JOIN_VERSES = False
G_QUOTES = True       # 따옴표를 그대로 보내 대화 억양을 합성기에 맡긴다.
USE_GOOGLE = False    # main 에서 시험 합성이 되면 켠다

PAST_DAYS = 7   # 다시 읽을 수 있게 남겨 두는 지난 날 수
AHEAD_DAYS = 7  # 미리 받아 두는 앞날 수 (이번 주 월~일이 늘 다 있게)

HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                   "AppleWebKit/537.36 (KHTML, like Gecko) "
                   "Chrome/126.0 Safari/537.36"),
    "Accept-Language": "ko-KR,ko;q=0.9",
}

# bible.cbck.or.kr/Knb 목차 그대로 (구약 46권, 신약 27권, 1328장)
BOOKS = [["Gn","창세기",50],["Ex","탈출기",40],["Lv","레위기",27],["Nm","민수기",36],["Dt","신명기",34],["Jos","여호수아기",24],["Jgs","판관기",21],["Ru","룻기",4],["1Sm","사무엘기 상권",31],["2Sm","사무엘기 하권",24],["1Kgs","열왕기 상권",22],["2Kgs","열왕기 하권",25],["1Chr","역대기 상권",29],["2Chr","역대기 하권",36],["Ezr","에즈라기",10],["Neh","느헤미야기",13],["Tb","토빗기",14],["Jdt","유딧기",16],["Est","에스테르기",10],["1Mc","마카베오기 상권",16],["2Mc","마카베오기 하권",15],["Jb","욥기",42],["Ps","시편",150],["Prv","잠언",31],["Eccl","코헬렛",12],["Sng","아가",8],["Wis","지혜서",19],["Sir","집회서",51],["Is","이사야서",66],["Jer","예레미야서",52],["Lam","애가",5],["Bar","바룩서",6],["Ez","에제키엘서",48],["Dn","다니엘서",14],["Hos","호세아서",14],["Jl","요엘서",4],["Am","아모스서",9],["Ob","오바드야서",1],["Jon","요나서",4],["Mi","미카서",7],["Na","나훔서",3],["Hb","하바쿡서",3],["Zep","스바니야서",3],["Hg","하까이서",2],["Zec","즈카르야서",14],["Mal","말라키서",3],["Mt","마태오 복음서",28],["Mk","마르코 복음서",16],["Lk","루카 복음서",24],["Jn","요한 복음서",21],["Acts","사도행전",28],["Rom","로마 신자들에게 보낸 서간",16],["1Cor","코린토 신자들에게 보낸 첫째 서간",16],["2Cor","코린토 신자들에게 보낸 둘째 서간",13],["Gal","갈라티아 신자들에게 보낸 서간",6],["Eph","에페소 신자들에게 보낸 서간",6],["Phil","필리피 신자들에게 보낸 서간",4],["Col","콜로새 신자들에게 보낸 서간",4],["1Thes","테살로니카 신자들에게 보낸 첫째 서간",5],["2Thes","테살로니카 신자들에게 보낸 둘째 서간",3],["1Tm","티모테오에게 보낸 첫째 서간",6],["2Tm","티모테오에게 보낸 둘째 서간",4],["Ti","티토에게 보낸 서간",3],["Phlm","필레몬에게 보낸 서간",1],["Heb","히브리인들에게 보낸 서간",13],["Jas","야고보 서간",5],["1Pt","베드로의 첫째 서간",5],["2Pt","베드로의 둘째 서간",3],["1Jn","요한의 첫째 서간",5],["2Jn","요한의 둘째 서간",1],["3Jn","요한의 셋째 서간",1],["Jude","유다 서간",1],["Rv","요한 묵시록",22]]
OT = 46
TOTAL = sum(b[2] for b in BOOKS)

CONTENTS_RE = re.compile(r'<div id="bibleContents"[^>]*>(.*?)<!-- 성경 Menu -->', re.S)
# 소제목(h3) 또는 절(번호 + 본문)을 나온 차례대로 읽는다.
PART_RE = re.compile(
    r'<h3>(.*?)</h3>'
    r'|<span class="highlight">\s*([^<]+?)\s*</span>.*?<div class="text-justify">(.*?)</div>',
    re.S)


def chapter_for(d: date):
    n = (d - EPOCH).days % TOTAL
    seq = n + 1
    for i, (code, name, count) in enumerate(BOOKS):
        if n < count:
            return {"code": code, "book": name, "chapter": n + 1, "seq": seq,
                    "testament": "구약" if i < OT else "신약"}
        n -= count
    raise AssertionError("unreachable")


def clean(raw_html: str) -> str:
    """각주 번호(<sup>)를 빼고 태그를 걷어낸다. 시편 등의 행 바꿈(<br>)은 \\n 으로 남긴다."""
    text = re.sub(r'<sup[^>]*>.*?</sup>', '', raw_html, flags=re.S)
    text = re.sub(r'<br\s*/?>', '\n', text)
    text = html.unescape(re.sub(r'<[^>]+>', '', text))
    lines = [re.sub(r'[ \t\r\f\v]+', ' ', ln).strip() for ln in text.split('\n')]
    return '\n'.join(ln for ln in lines if ln)


def fetch_chapter(d: date) -> dict:
    ch = chapter_for(d)
    url = f"{BASE}/{ch['code']}/{ch['chapter']}"
    r = requests.get(url, headers=HEADERS, timeout=30)
    r.raise_for_status()
    r.encoding = "utf-8"
    m = CONTENTS_RE.search(r.text)
    if not m:
        raise ValueError(f"{url}: 본문 영역을 찾지 못했습니다.")
    items = []
    for head, num, body in PART_RE.findall(m.group(1)):
        if head:
            t = clean(head)
            if t:
                items.append({"h": t})
        else:
            t = clean(body)
            if t:
                items.append({"v": num.strip(), "t": t})
    if not any("v" in it for it in items):
        raise ValueError(f"{url}: 절을 하나도 읽지 못했습니다.")
    return {"date": d.isoformat(), **ch, "total": TOTAL, "url": url, "items": items}


def say_text(t: str) -> str:
    """bible_read.html 의 sayText 와 같다: 시편 번호 '(22)'·대괄호 정리.
    시처럼 행을 바꾼 곳은 행 끝에 문장부호가 없으면 쉼표를 넣어 잠깐 쉬게 한다 (맏아들\n나의 힘 → 맏아들, 나의 힘)."""
    t = re.sub(r'^\(\d+\)\s*', '', t)
    t = re.sub(r'[\[\]]', '', t).strip()
    t = re.sub(r'(?<![.,?!;:“”‘’′\s])\n', ',\n', t)
    return re.sub(r'\s*\n\s*', ' ', t)


def speech_chunks(t: str, inq: bool) -> tuple:
    """한 절을 서술과 대화(따옴표 안의 말)로 나눠 [(읽을 글, 대화인가)] 와 절이 끝날 때 “ ” 안인지를 돌려준다.
    bible_read.html 의 sayChunks 와 같다.
    · “ ”(큰따옴표) 안은 대화. 대화가 다음 절로 이어지면 inq 로 넘겨받는다.
      절의 첫 큰따옴표가 ” 면 대화 안에서 시작한 절이고, 절 가운데의 “ 로 시작하면 서술에서 시작한 절이다.
    · 대화 밖의 ‘ ’ 는 문장(. ? ! 로 끝남)이면 속생각·인용한 말이라 대화로, 낱말이면 따옴표만 뺀다.
    · 따옴표 글자는 모두 뺀다. 다음 조각이 이어지는데 끝에 문장부호가 없으면 쉼표를 붙여 이어지는 억양으로 읽게 한다."""
    t = say_text(t)
    first = next((c for c in t if c in "“”"), None)
    if first == "”":
        inq = True
    elif first == "“" and not t.startswith("“"):
        inq = False
    chunks, buf = [], []

    def flush(kind: bool):
        text = re.sub(r"\s+", " ", "".join(buf)).strip()
        buf.clear()
        if re.search(r"\w", text):
            text = re.sub(r"^[,.\s]+", "", text)
            if chunks and chunks[-1][1] == kind:
                chunks[-1] = (chunks[-1][0] + " " + text, kind)
            else:
                chunks.append((text, kind))

    i = 0
    while i < len(t):
        c = t[i]
        if c == "“":
            flush(inq)
            inq = True
        elif c == "”":
            flush(inq)
            inq = False
        elif c == "‘" and not inq:
            j = t.find("’", i + 1)
            inner = t[i + 1:j].strip() if j > 0 else ""
            if inner[-1:] in (".", "?", "!"):
                flush(False)
                buf.append(inner)
                flush(True)
                i = j + 1
                continue
        elif c not in "‘’′":
            buf.append(c)
        i += 1
    flush(inq)
    for k in range(len(chunks) - 1):
        text, kind = chunks[k]
        if text[-1] not in ".?!,":
            chunks[k] = (text + ",", kind)
    return chunks, inq


def sino(n: int) -> str:
    """장 번호를 한자어 수사로 (1 → 일, 23 → 이십삼, 150 → 백오십).
    숫자 그대로 두면 음성이 '1장'을 '한 장'으로 읽는다."""
    d = "영일이삼사오육칠팔구"
    out = ""
    for unit, place in ((100, "백"), (10, "십")):
        q, n = divmod(n, unit)
        if q:
            out += ("" if q == 1 else d[q]) + place
    return out + (d[n] if n else "")


def speech_parts(day: dict) -> list:
    """읽는 차례 — bible_read.html 의 parts 와 같은 순서(장 제목, 소제목·절).
    (종류 'title'·'heading'·'verse', [(읽을 글, 대화인가)]) 목록을 돌려준다."""
    parts = [("title", [(f"{day['book']} {sino(day['chapter'])}장", False)])]
    inq = False   # 장마다 서술에서 시작한다
    for it in day["items"]:
        if "h" in it:
            parts.append(("heading", [(re.sub("[“”‘’′]", "", it["h"]), False)]))
        else:
            chunks, inq = speech_chunks(it["t"], inq)
            parts.append(("verse", chunks or [(say_text(it["t"]), False)]))
    return parts


def speech_runs(day: dict) -> list:
    """한 번에 합성할 덩어리로 묶는다. 장 제목·소제목은 하나씩, 본문은 소제목 사이에서
    서술(또는 대화)이 이어지는 동안 여러 절을 한 덩어리로 묶는다.
    [{'kind', 'dialogue', 'pieces': [(부분 번호, 읽을 글, 그 부분의 첫 조각인가)]}]"""
    runs = []
    for p, (kind, chunks) in enumerate(speech_parts(day)):
        if kind != "verse":
            runs.append({"kind": kind, "dialogue": False, "pieces": [(p, chunks[0][0], True)]})
            continue
        for k, (text, dialogue) in enumerate(chunks):
            last = runs[-1] if runs else None
            if last and last["kind"] == "verse" and last["dialogue"] == dialogue \
                    and not (k == 0 and sum(len(t) + 1 for _, t, _ in last["pieces"]) > MAX_RUN_CHARS):
                # 문장부호 없이 끝난 절(…덤벼들었어도)에 다음 절을 이어 붙일 때는 쉼표를 넣어 잠깐 쉬게 한다
                q, t, first = last["pieces"][-1]
                if t[-1] not in ".?!,":
                    last["pieces"][-1] = (q, t + ",", first)
                last["pieces"].append((p, text, k == 0))
            else:
                runs.append({"kind": "verse", "dialogue": dialogue, "pieces": [(p, text, k == 0)]})
    return runs


def gap_after(run: dict, nxt: dict | None) -> float:
    """본문 덩어리 뒤의 쉼(초) — 끝 무음을 덜어 낸 뒤 더한다."""
    if nxt is None or nxt["kind"] != "verse":
        return GAP_SECTION                       # 소제목·장 끝 앞
    if not nxt["pieces"][0][2]:
        return PAUSE_SWITCH                      # 같은 절 안에서 서술 ↔ 대화
    return GAP_SENTENCE if run["pieces"][-1][1][-1] in ".?!" else GAP_CLAUSE


def silent_frames(sample: bytes, seconds: float) -> bytes:
    """합성된 mp3 의 첫 프레임 머리(헤더)를 본떠 같은 형식의 '소리 없는 프레임'을 만든다.
    edge-tts 는 24kHz·48kbps 모노 MP3(프레임 하나 144바이트 = 0.024초)를 내므로
    바이트 수로 길이를 재는 방식(BYTES_PER_SEC)도 그대로 맞는다.
    부가 정보(side info)와 본문이 모두 0인 프레임은 재생기가 무음으로 읽는다."""
    i = 0
    if sample[:3] == b"ID3":   # 혹시 ID3 태그가 붙어 오면 건너뛴다
        size = (sample[6] << 21) | (sample[7] << 14) | (sample[8] << 7) | sample[9]
        i = 10 + size
    while i + 4 <= len(sample) and not (sample[i] == 0xFF and (sample[i + 1] & 0xE0) == 0xE0):
        i += 1
    if i + 4 > len(sample):
        return b""
    h = bytearray(sample[i:i + 4])
    h[2] &= 0xFD                         # 덧붙임(padding) 비트를 끈다 → 프레임 길이가 늘 같다
    frame_len = 144                      # 24kHz·48kbps MPEG-2 Layer III: 72 × 48000 / 24000
    frame = bytes(h) + b"\x00" * (frame_len - 4)
    n = max(1, round(seconds / 0.024))
    return frame * n


def first_frame(sample: bytes) -> int:
    """mp3 첫 프레임이 시작하는 바이트 위치 (ID3 태그가 있으면 건너뛴다)."""
    i = 0
    if sample[:3] == b"ID3":
        i = 10 + ((sample[6] << 21) | (sample[7] << 14) | (sample[8] << 7) | sample[9])
    while i + 1 < len(sample) and not (sample[i] == 0xFF and (sample[i + 1] & 0xE0) == 0xE0):
        i += 1
    return i


def trim_tail(piece: bytes, end: float | None) -> bytes:
    """말소리가 끝난 시각(end, 초) 조금 뒤에서 mp3 를 프레임 단위로 잘라 끝의 무음을 덜어 낸다.
    뒤쪽 프레임만 버리므로 앞 프레임 소리는 그대로다. end 를 모르면 그대로 둔다."""
    if end is None:
        return piece
    keep = first_frame(piece) + int((end + 0.08) / FRAME_SEC + 1) * FRAME_BYTES
    return piece[:keep] if keep < len(piece) else piece


async def synth(text: str, voice: str, dialogue: bool = False) -> tuple:
    """(mp3, 낱말 경계 [(시작 초, 끝 초, 낱말)]) — 낱말 경계를 못 받으면 빈 목록."""
    import edge_tts
    rate, pitch = (DLG_RATE, DLG_PITCH) if dialogue else (TTS_RATE, "+0Hz")
    for attempt in range(3):
        try:
            data, words = b"", []
            try:
                comm = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch, boundary="WordBoundary")
            except TypeError:   # 낱말 경계를 고르는 인자가 없는 옛 판
                comm = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch)
            async for ch in comm.stream():
                if ch["type"] == "audio":
                    data += ch["data"]
                elif ch["type"] == "WordBoundary":
                    words.append((ch["offset"] / 1e7, (ch["offset"] + ch["duration"]) / 1e7, ch["text"]))
            if data:
                return data, words
        except Exception as e:
            print("  tts retry:", e, file=sys.stderr)
        await asyncio.sleep(2 + attempt * 3)
    raise RuntimeError(f"TTS 실패: {text[:30]}")


def piece_starts(text: str, words: list, starts: list, length: float) -> list:
    """덩어리 글(text) 안에서 starts(글자 위치)마다 그 자리를 읽기 시작하는 시각(초)을 찾는다.
    합성기가 알려 주는 낱말 경계를 본문 낱말과 차례로 짝짓는다. 경계의 낱말 글자가 가끔 어긋나 오므로
    ('도구. 나'·'구. 나는'), 글자가 같은 것만 짝짓고 어긋난 것은 건너뛴다(앞으로 세 낱말까지 찾아 본다).
    · 절 첫 낱말이 짝지어졌으면 그 낱말 조금 앞(앞 낱말이 끝난 뒤)이 시작이다.
    · 못 짝지었으면 앞뒤로 짝지은 낱말 사이에서 가장 길게 쉰 곳 뒤를 시작으로 본다 (절은 대개 쉼 뒤에 시작한다).
    · 짝지은 낱말이 하나도 없으면 글자 수 비율로 어림한다."""
    norm = lambda w: re.sub(r"\W", "", w)   # noqa: E731
    toks = [(m.start(), norm(m.group())) for m in re.finditer(r"\S+", text) if norm(m.group())]
    match = [None] * len(toks)   # 낱말 → 짝지은 경계 번호
    ti = 0
    for b, (_, _, w) in enumerate(words):
        w = norm(w)
        for k in range(ti, min(ti + 4, len(toks))):
            if toks[k][1] == w:
                match[k], ti = b, k + 1
                break
    out = []
    for c in starts:
        tc = next((k for k, t in enumerate(toks) if t[0] >= c), None)
        if tc is None:
            out.append(length * c / max(1, len(text)))
        elif match[tc] is not None:
            b = match[tc]
            out.append(max(words[b - 1][1] if b else 0.0, words[b][0] - 0.1))
        else:
            bp = next((match[k] for k in range(tc - 1, -1, -1) if match[k] is not None), None)
            bn = next((match[k] for k in range(tc + 1, len(toks)) if match[k] is not None), None)
            if bp is None and bn is None:
                out.append(length * c / max(1, len(text)))
                continue
            lo, hi = (bp if bp is not None else 0), (bn if bn is not None else len(words) - 1)
            k = max(range(lo, hi), key=lambda k: words[k + 1][0] - words[k][1], default=None)
            out.append(words[k + 1][0] - 0.1 if k is not None else words[hi][0] - 0.1)
    return out


async def build_audio(day: dict) -> dict:
    voice, name = voice_for(date.fromisoformat(day["date"]))
    runs = speech_runs(day)
    out, marks = b"", [0.0] * (len(day["items"]) + 1)
    for r, run in enumerate(runs):
        base = len(out) / BYTES_PER_SEC
        text = " ".join(t for _, t, _ in run["pieces"])
        piece, words = await synth(text, voice, run["dialogue"])
        offs, c = [], 0
        for _, t, _ in run["pieces"]:
            offs.append(c)
            c += len(t) + 1
        found = piece_starts(text, words, offs, len(piece) / BYTES_PER_SEC)
        for k, (p, _, first) in enumerate(run["pieces"]):
            if first:   # 덩어리 첫 조각은 덩어리 시작에서, 나머지는 그 절 첫 낱말 조금 앞에서
                marks[p] = round(base + (found[k] if k else 0.0), 2)
        if run["kind"] == "verse":
            end = words[-1][1] if words else None
            out += trim_tail(piece, end) + silent_frames(piece, gap_after(run, runs[r + 1] if r + 1 < len(runs) else None))
        else:
            out += piece + silent_frames(piece, PAUSE_TITLE if run["kind"] == "title" else PAUSE_HEADING)
    for p in range(1, len(marks)):   # 혹시 어림이 어긋나도 시각은 앞으로만 간다
        marks[p] = max(marks[p], marks[p - 1])
    AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    (AUDIO_DIR / f"{day['date']}.mp3").write_bytes(out)
    # url 은 워크플로가 bible-audio 브랜치에 올린 뒤 그 커밋으로 채운다.
    return {"ver": AUDIO_VER, "file": f"{day['date']}.mp3", "voice": voice, "voice_name": name,
            "duration": round(len(out) / BYTES_PER_SEC, 1), "marks": marks}


_g_opts = {"rate": True}


def g_synth(text: str, voice: str):
    """Google Chirp 3 HD 로 합성해 24kHz 16비트 모노 PCM(numpy int16 배열)을 돌려준다."""
    import numpy as np
    for attempt in range(5):
        cfg = {"audioEncoding": "LINEAR16", "sampleRateHertz": G_SR}
        if _g_opts["rate"]:
            cfg["speakingRate"] = G_RATE
        body = {"input": {"text": text}, "voice": {"languageCode": "ko-KR", "name": voice}, "audioConfig": cfg}
        try:
            r = requests.post(G_URL, json=body, headers={"X-Goog-Api-Key": GOOGLE_KEY}, timeout=90)
        except requests.RequestException as e:
            print("  google tts retry:", e, file=sys.stderr)
            time.sleep(2 + attempt * 3)
            continue
        if r.status_code == 200:
            raw = base64.b64decode(r.json()["audioContent"])
            if raw[:4] == b"RIFF":
                with wave.open(io.BytesIO(raw)) as w:
                    if (w.getframerate(), w.getsampwidth(), w.getnchannels()) != (G_SR, 2, 1):
                        raise RuntimeError(f"Google TTS 형식이 다릅니다: {w.getparams()}")
                    raw = w.readframes(w.getnframes())
            return np.frombuffer(raw, dtype="<i2").astype(np.int16)
        msg = r.text[:300]
        if r.status_code == 400 and _g_opts["rate"] and re.search(r"(?i)speaking.?rate|\bpace\b", msg):
            _g_opts["rate"] = False          # 이 음성이 말 빠르기 조절을 받지 않으면 빼고 보낸다
            print("  google tts: speakingRate 없이 다시 보냅니다:", msg, file=sys.stderr)
            continue
        if r.status_code in (429, 500, 502, 503, 504):
            print("  google tts retry:", r.status_code, msg, file=sys.stderr)
            time.sleep(5 + attempt * 10)
            continue
        raise RuntimeError(f"Google TTS {r.status_code}: {msg}")
    raise RuntimeError(f"Google TTS 실패: {text[:30]}")


def g_quiet(x):
    """10ms 마다 소리가 없는가(True)를 돌려준다. 큰 말소리(95백분위)보다 34dB 넘게 작으면 무음으로 본다."""
    import numpy as np
    hop = G_SR // 100
    n = len(x) // hop
    if n == 0:
        return np.zeros(0, dtype=bool)
    e = np.sqrt((x[:n * hop].astype(np.float32).reshape(n, hop) ** 2).mean(axis=1))
    return e < max(float(np.percentile(e, 95)) * 0.02, 30.0)


def g_trim(x):
    """앞뒤 무음과 숨소리를 덜어 낸다.
    Chirp 3 HD 는 절 첫머리에서 숨을 0.5~1초 들이쉬어(말소리보다 30~40dB 작다) 절 사이가 길게 늘어졌다.
    또렷한 말소리(큰 소리의 10% 이상)가 시작하기 전은 0.12초만 남기고(약한 첫소리 'ㅅ·ㅎ' 몫),
    끝난 뒤는 잦아드는 소리 0.25초까지만 남긴다."""
    import numpy as np
    hop = G_SR // 100
    n = len(x) // hop
    if n == 0:
        return x
    e = np.sqrt((x[:n * hop].astype(np.float32).reshape(n, hop) ** 2).mean(axis=1))
    ref = float(np.percentile(e, 95))
    loud = (e >= ref * 0.10).nonzero()[0]
    if len(loud) == 0:
        return x
    soft = e >= max(ref * 0.02, 30.0)
    i = loud[0]
    lo = max(0, i - 12)
    while i > lo and soft[i - 1]:
        i -= 1
    j = loud[-1] + 1
    hi = min(n, j + 25)
    while j < hi and soft[j]:
        j += 1
    a = max(0, i * hop - int(0.03 * G_SR))
    b = min(len(x), j * hop + int(0.06 * G_SR))
    return x[a:b]


def g_weight(t: str) -> float:
    """읽는 데 걸리는 시간 어림: 글자 하나 1, 쉼표 등 3, 문장 끝 5."""
    return len(re.findall(r"\w", t)) + 3 * len(re.findall(r"[,;:]", t)) + 5 * len(re.findall(r"[.?!]", t))


def g_inner_starts(x, texts: list, durs: list | None = None) -> list:
    """한 번에 합성한 여러 절(texts) 가운데 둘째 절부터 시작 시각(초)을 찾는다.
    절마다 따로 합성해 잰 길이(durs) 비율로 어림한 시각에서 가장 가까운 쉼(0.12초 이상 무음) 끝을 고른다.
    durs 가 없으면 글자 수로 어림한다. 절은 대개 쉼 뒤에 시작한다."""
    q = g_quiet(x)
    gaps, k = [], 0          # (쉼 시작, 쉼 끝) — 앞뒤 끝의 무음은 뺀다
    while k < len(q):
        if q[k]:
            j = k
            while j < len(q) and q[j]:
                j += 1
            if k > 0 and j < len(q) and j - k >= 12:
                gaps.append((k / 100, j / 100))
            k = j
        else:
            k += 1
    dur = len(x) / G_SR
    w = durs if durs else [g_weight(t) for t in texts]
    total = sum(w) or 1
    win = max(0.6, dur * 0.08) if durs else max(1.5, dur * 0.2)
    out, acc, prev = [], 0.0, 0.0
    for wk in w[:-1]:
        acc += wk
        est = dur * acc / total
        cands = [g for g in gaps if g[1] > prev + 0.2 and abs(g[1] - est) <= win]
        if cands:
            g = min(cands, key=lambda g: abs(g[1] - est) - min(0.3, (g[1] - g[0]) * 0.5))
            s = max(g[0], g[1] - 0.06)
        else:
            s = est
        out.append(s)
        prev = s
    return out


def g_groups(day: dict) -> list:
    """한 번에 합성할 덩어리: 장 제목 · 소제목 하나씩, 본문은 문장이 끝나는 절까지 이어 묶는다.
    [{'kind', 'parts': [(부분 번호, 읽을 글)], 'end': 문장이 끝났는가}]"""
    groups = [{"kind": "title", "parts": [(0, f"{day['book']} {sino(day['chapter'])}장")], "end": True}]
    for p, it in enumerate(day["items"], start=1):
        if "h" in it:
            groups.append({"kind": "heading", "parts": [(p, re.sub("[“”‘’′]", "", it["h"]))], "end": True})
            continue
        t = say_text(it["t"])
        if not G_QUOTES:
            t = re.sub(r"\s+", " ", re.sub("[“”‘’′]", "", t)).strip()
        last = groups[-1]
        if G_JOIN_VERSES and last["kind"] == "verse" and not last["end"] \
                and sum(len(s) + 1 for _, s in last["parts"]) + len(t) <= G_MAX_CHARS:
            q, s = last["parts"][-1]
            if not re.search(r"[.?!,;:][”’′]*$", s):   # 문장부호 없이 끝난 절에 이어 붙일 때는 쉼표로 잠깐 쉰다
                last["parts"][-1] = (q, s + ",")
            last["parts"].append((p, t))
        else:
            last = {"kind": "verse", "parts": [(p, t)]}
            groups.append(last)
        last["end"] = bool(re.search(r"[.?!][”’′]*$", t))
    return groups


def build_audio_google(day: dict) -> dict:
    import lameenc
    import numpy as np
    voice, name = voice_for(date.fromisoformat(day["date"]), google=True)
    groups = g_groups(day)
    pcm, n, marks = [], 0, [0.0] * (len(day["items"]) + 1)
    silence = lambda s: np.zeros(int(s * G_SR), dtype=np.int16)   # noqa: E731
    for g, grp in enumerate(groups):
        x = g_trim(g_synth(" ".join(t for _, t in grp["parts"]), voice))
        base = n / G_SR
        marks[grp["parts"][0][0]] = round(base, 2)
        if len(grp["parts"]) > 1:
            # 문장이 여러 절에 걸치면 절마다 따로도 합성해 길이를 잰다 (어디서 절이 바뀌는지 어림하는 데만 쓴다)
            durs = [len(g_trim(g_synth(t, voice))) / G_SR for _, t in grp["parts"]]
            for (p, _), s in zip(grp["parts"][1:], g_inner_starts(x, [t for _, t in grp["parts"]], durs)):
                marks[p] = round(base + s, 2)
        nxt = groups[g + 1] if g + 1 < len(groups) else None
        if grp["kind"] == "title":
            pause = G_PAUSE_TITLE
        elif grp["kind"] == "heading":
            pause = G_PAUSE_HEADING
        elif nxt is None or nxt["kind"] != "verse":
            pause = G_PAUSE_SECTION
        else:
            pause = G_PAUSE_SENTENCE if grp["end"] else G_PAUSE_CLAUSE
        for a in (x, silence(pause)):
            pcm.append(a)
            n += len(a)
    for p in range(1, len(marks)):   # 시각은 앞으로만 간다
        marks[p] = max(marks[p], marks[p - 1])
    enc = lameenc.Encoder()
    enc.set_bit_rate(G_KBPS)
    enc.set_in_sample_rate(G_SR)
    enc.set_channels(1)
    enc.set_quality(2)
    mp3 = enc.encode(np.concatenate(pcm).tobytes()) + enc.flush()
    AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    (AUDIO_DIR / f"{day['date']}.mp3").write_bytes(mp3)
    return {"ver": G_AUDIO_VER, "file": f"{day['date']}.mp3", "voice": voice, "voice_name": name,
            "kbps": G_KBPS, "duration": round(n / G_SR, 1), "marks": marks}


def make_audio(day: dict) -> dict:
    if USE_GOOGLE:
        try:
            return build_audio_google(day)
        except Exception as e:
            print("  google tts failed, edge-tts instead:", day["date"], e, file=sys.stderr)
    return asyncio.run(build_audio(day))


def reuse_audio(old: dict | None, day: dict) -> dict | None:
    """지난번에 만든 같은 장의 음성을 그 주소에서 내려받아 다시 쓴다. 못 쓰면 None.
    Google 음성을 쓰는 동안은 Google 로 만든 것만, 아니면 edge-tts 로 만든 것만 다시 쓴다."""
    a = (old or {}).get("audio")
    voice, name = voice_for(date.fromisoformat(day["date"]), google=USE_GOOGLE)
    if not a or a.get("ver") != (G_AUDIO_VER if USE_GOOGLE else AUDIO_VER) or not a.get("url") \
            or old.get("code") != day["code"] \
            or old.get("chapter") != day["chapter"] or old.get("items") != day["items"] \
            or a.get("voice", VOICES[0][0]) != voice:   # 목소리를 적기 전 파일은 모두 현수
        return None
    try:
        r = requests.get(a["url"], timeout=60)
        r.raise_for_status()
        if abs(len(r.content) / (a.get("kbps", 48) * 125) - a["duration"]) > 1.5:
            return None
    except Exception as e:
        print("  audio reuse failed:", day["date"], e, file=sys.stderr)
        return None
    AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    (AUDIO_DIR / a["file"]).write_bytes(r.content)
    a = {k: v for k, v in a.items() if k != "url"}   # url 은 워크플로가 새 커밋으로 채운다
    a.update(voice=voice, voice_name=name)
    return a


def main() -> int:
    global USE_GOOGLE
    want_audio = "--audio" in sys.argv
    today = datetime.now(KST).date()
    try:
        old = {d["date"]: d for d in json.loads(OUT.read_text(encoding="utf-8")).get("days", [])}
    except Exception:
        old = {}

    days = []
    for k in range(-PAST_DAYS, AHEAD_DAYS + 1):
        d = today + timedelta(days=k)
        if d < EPOCH:
            continue
        try:
            days.append(fetch_chapter(d))
        except Exception as e:
            print("bible chapter fetch/parse failed:", d, e, file=sys.stderr)
            if k in (0, 1):
                return 1          # 오늘·내일은 꼭 있어야 한다
            if d.isoformat() in old:
                days.append({x: v for x, v in old[d.isoformat()].items() if x != "audio"})

    if want_audio:
        if GOOGLE_KEY:   # 키가 맞고 합성이 되는지 짧게 시험한다. 안 되면 이번에는 edge-tts 로 만든다.
            try:
                r = requests.get(G_URL.replace("text:synthesize", "voices"), params={"languageCode": "ko-KR"},
                                 headers={"X-Goog-Api-Key": GOOGLE_KEY}, timeout=30)
                if r.status_code != 200:
                    raise RuntimeError(f"voices {r.status_code}: {r.text[:300]}")
                names = [v["name"] for v in r.json().get("voices", [])]
                print("Google 한국어 Chirp 3 HD 음성:", ", ".join(sorted(n for n in names if "Chirp3-HD" in n)))
                missing = [v for v, _ in G_VOICES if v not in names]
                if missing:
                    raise RuntimeError(f"쓰려는 음성이 없습니다: {missing}")
                g_synth("성경", G_VOICES[0][0])
                USE_GOOGLE = True
                print("Google Chirp 3 HD 음성으로 만듭니다. 말 빠르기 조절:", "됨" if _g_opts["rate"] else "안 됨")
            except Exception as e:
                print("Google TTS 를 쓸 수 없어 edge-tts 로 만듭니다:", e, file=sys.stderr)
        # 'bible-audio' 브랜치를 이번 파일들로 통째로 덮어쓰므로(워크플로), 날마다 모든 날의
        # mp3 가 build/bible_audio 에 있어야 한다 — 지난번 것을 내려받거나 새로 만든다.
        for day in days:
            try:
                day["audio"] = reuse_audio(old.get(day["date"]), day) or make_audio(day)
                print("  audio:", day["date"], day["audio"]["duration"], "s", day["audio"]["voice"])
            except Exception as e:
                print("bible audio failed:", e, file=sys.stderr)   # 음성 없이도 본문은 저장한다

    data = {
        "updated": datetime.now(KST).strftime("%Y-%m-%d %H:%M"),
        "source": BASE,
        "days": days,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
        f.write("\n")

    print("saved:", OUT)
    for d in days:
        print(" ", d["date"], d["book"], d["chapter"], "장,", sum("v" in it for it in d["items"]), "절")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
