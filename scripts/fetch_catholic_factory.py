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

날마다 어떤 영상을 보여 줄지도 여기서 상영표(schedule)로 짜 두고, 화면은
오늘 날짜의 것을 보여 준다. 축일·시기 영상이 먼저이고, 나머지 날에는 한 번도
안 나온 영상부터, 그다음은 나온 지 오래된 영상부터 하루 한 편씩 나온다.
영상별 마지막으로 나온 날(shown)은 이전 상영표를 이어받아 쌓는다.

GitHub Actions에서 주기적으로 실행됨.
"""

import json
import re
import sys
from datetime import date, datetime, timedelta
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
MARTYRS_RE = re.compile(r"순교자")
LENT_RE = re.compile(r"사순\s*시기")
ADVENT_RE = re.compile(r"대림\s*시기")
# 시기 표시가 없어도 성탄·부활 이야기인 영상('[크리스마스 특집]', '고요한 밤 거룩한 밤', '부활절 풍습' 등)
CHRISTMAS_RE = re.compile(r"크리스마스|성탄|고요한 밤")
EASTER_RE = re.compile(r"부활")

# 재생목록에는 대림 시기 영상이 2편뿐이라 대림 동안 같은 영상이 번갈아 나왔다.
# 같은 채널(천주교 서울대교구 사목국)의 다른 대림 묵상 영상과 다른 가톨릭 채널의 짧은 대림 묵상을
# 대림 묶음에 더한다 (videoId, 카드에 보일 제목[, 대림 제몇 주]). 해마다 같은 내용으로 쓸 수 있는 영상만 골랐다.
# 주차가 붙은 영상은 그 주에만 나온다 — 화면은 그 주 주일부터 적은 순서대로 하루에 한 편씩 보여 주고,
# 남은 날에는 주차가 없는 영상을 돌려 보여 준다.
EXTRA_ADVENT = [
    ("QHIWgamqmQI", "[대림 제1주일 특강] 주 예수 그리스도를 입으십시오 (황인수 이냐시오 신부) / 가톨릭신문", 1),
    ("WmJ6IvBS1rg", "[대림 묵상 1] \"나는 나자렛의 작은 여인, 마리아입니다\" / 서울대교구 사목국", 1),
    ("56PtPr0UoDg", "[대림 제1주] 양승국 신부와 함께하는 대림 묵상 '아래로 좀 내려가 볼까요?' / 가톨릭신문", 1),
    ("UopvDiAITsU", "대림 시기 묵상 1주차 — 집에서, 직장에서 묵상하는 나만의 성탄 / 가톨릭북", 1),
    ("1Y1-Mo44tcc", "[대림 제2주일 특강] 회개하여라, 하늘 나라가 가까이 왔다 (황인수 이냐시오 신부) / 가톨릭신문", 2),
    ("FdwuNFRStf0", "[대림 묵상 2] \"나는 의로운 사람, 요셉입니다\" / 서울대교구 사목국", 2),
    ("rkCxLZuYNxg", "[대림 제2주] 양승국 신부와 함께하는 대림 묵상 '주님이 나를 더 기다리십니다' / 가톨릭신문", 2),
    ("VXokTVZtgs8", "대림 시기 묵상 2주차 — 집에서, 직장에서 묵상하는 나만의 성탄 / 가톨릭북", 2),
    ("j5HhGKILWxY", "[대림 제3주일 특강] 오실 분이 선생님이십니까? (황인수 이냐시오 신부) / 가톨릭신문", 3),
    ("0opm8MlJnwQ", "[대림 묵상 3] \"나는 양들을 돌보는 목동입니다\" / 서울대교구 사목국", 3),
    ("cvxjqpBu_pg", "[대림 제3주] 양승국 신부와 함께하는 대림 묵상 '이 또한 지나갑니다' / 가톨릭신문", 3),
    ("ysxPfIlzAbI", "대림 시기 묵상 3주차 — 집에서, 직장에서 묵상하는 나만의 성탄 / 가톨릭북", 3),
    ("8AwODjRX8u0", "[대림 제4주일 특강] 하느님께서 우리와 함께 계시다, 임마누엘 (황인수 이냐시오 신부) / 가톨릭신문", 4),
    ("v94_C_J9jsc", "[대림 묵상 4] \"나는 메시아를 기다려온 베들레헴입니다\" / 서울대교구 사목국", 4),
    ("dLXIFmWN-k8", "[대림 제4주] 양승국 신부와 함께하는 대림 묵상 '결국 깨어있는 삶입니다' / 가톨릭신문", 4),
    ("I3V-rAqfNm8", "대림 시기 묵상 4주차 — 집에서, 직장에서 묵상하는 나만의 성탄 / 가톨릭북", 4),
    ("fmP7--YlE5E", "[대림 묵상] 네 번째 동방 박사 '알타반' / 서울대교구 사목국"),
    ("EUcCh19E9Zg", "[대림시기 묵상] '겸손'에 관한 50가지 질문 — 메리 델 발 추기경의 '겸손의 기도' / 서울대교구 사목국"),
    ("qAbRV95Vyvs", "판공성사를 위한 참회기도 묵상 — 하느님을 향한 세 가지 성찰 / 서울대교구 사목국"),
    ("KN0XAXQn2L0", "[프란치스코의 권고와 함께하는 대림 묵상] 아무도 교만하지 말고 주님의 십자가를 자랑할 것입니다 / 작은형제회"),
    ("UqCVi1tWjjg", "[프란치스코의 권고와 함께하는 대림 묵상] 악습을 몰아내는 덕 / 작은형제회"),
    ("PGLZIIkHYPg", "[프란치스코의 권고와 함께하는 대림 묵상] 선을 잃지 않도록 감춥시다 / 작은형제회"),
    ("nDoPMfX6Cro", "의로운 사람, 요셉의 꿈 — 대림 시기 묵상 3분 뮤지컬 / 피앗스튜디오"),
    ("dZsAyMDJA1A", "마니피캇: 소녀 마리아의 노래 — 대림 시기 묵상 3분 뮤지컬 / 피앗스튜디오"),
    ("XARHlDFMX1s", "대림초의 의미 — 가톨릭은 상식이지! / cpbc"),
]
# 사순 금요일에 1처부터 14처까지 차례로 이어 보는 '예수님과 함께 걷는 십자가의 길' (서울대교구 사목국).
# 사목국 재생목록은 처 순서가 섞여 있어, 순서대로 이어지도록 영상 id 를 1처부터 적는다.
STATIONS_OF_CROSS = [
    "btHyXhgtmKA", "NTdldLachFA", "CwoyhFWrL78", "_DlmJr9ILLU", "sDs7dcdHR1Q", "tgtMYW52stY", "1ZkQEFei05A",
    "DrrGWKdwOpc", "8Su9DS_YGyU", "aNrX4z5lA3o", "Z_HGGylUSVo", "QuiRP9B-OlQ", "RPDIWRmDljQ", "z1idV3rPePo",
]

# 사순 시기 영상도 재생목록에 1편뿐이라 대림과 같은 방법으로 더한다.
EXTRA_LENT = [
    ("btHyXhgtmKA", "[사순 묵상] 예수님과 함께 걷는 십자가의 길 — 제1처. 예수님께서 사형 선고 받으심을 묵상합시다 / 서울대교구 사목국"),
    ("NTdldLachFA", "[사순 묵상] 예수님과 함께 걷는 십자가의 길 — 제2처. 예수님께서 십자가 지심을 묵상합시다 / 서울대교구 사목국"),
    ("CwoyhFWrL78", "[사순 묵상] 예수님과 함께 걷는 십자가의 길 — 제3처. 예수님께서 기력이 떨어져 넘어지심을 묵상합시다 / 서울대교구 사목국"),
    ("_DlmJr9ILLU", "[사순 묵상] 예수님과 함께 걷는 십자가의 길 — 제4처. 예수님께서 성모님을 만나심을 묵상합시다 / 서울대교구 사목국"),
    ("sDs7dcdHR1Q", "[사순 묵상] 예수님과 함께 걷는 십자가의 길 — 제5처. 시몬이 예수님을 도와 십자가 짐을 묵상합시다 / 서울대교구 사목국"),
    ("tgtMYW52stY", "[사순 묵상] 예수님과 함께 걷는 십자가의 길 — 제6처. 베로니카, 수건으로 예수님의 얼굴을 닦아드림을 묵상합시다 / 서울대교구 사목국"),
    ("1ZkQEFei05A", "[사순 묵상] 예수님과 함께 걷는 십자가의 길 — 제7처. 기력이 다하신 예수님께서 두 번째 넘어지심을 묵상합시다 / 서울대교구 사목국"),
    ("DrrGWKdwOpc", "[사순 묵상] 예수님과 함께 걷는 십자가의 길 — 제8처. 예수님께서 예루살렘 부인들을 위로하심을 묵상합시다 / 서울대교구 사목국"),
    ("8Su9DS_YGyU", "[사순 묵상] 예수님과 함께 걷는 십자가의 길 — 제9처. 예수님께서 세 번째 넘어지심을 묵상합시다 / 서울대교구 사목국"),
    ("aNrX4z5lA3o", "[사순 묵상] 예수님과 함께 걷는 십자가의 길 — 제10처. 예수님께서 옷 벗김 당하심을 묵상합시다 / 서울대교구 사목국"),
    ("Z_HGGylUSVo", "[사순 묵상] 예수님과 함께 걷는 십자가의 길 — 제11처. 예수님께서 십자가에 못박히심을 묵상합시다 / 서울대교구 사목국"),
    ("QuiRP9B-OlQ", "[사순 묵상] 예수님과 함께 걷는 십자가의 길 — 제12처. 예수님께서 십자가 위에서 돌아가심을 묵상합시다 / 서울대교구 사목국"),
    ("RPDIWRmDljQ", "[사순 묵상] 예수님과 함께 걷는 십자가의 길 — 제13처. 제자들이 예수님 시신을 십자가에서 내림을 묵상합시다 / 서울대교구 사목국"),
    ("z1idV3rPePo", "[사순 묵상] 예수님과 함께 걷는 십자가의 길 — 제14처. 예수님께서 무덤에 묻히심을 묵상합시다 / 서울대교구 사목국"),
    ("HOwTGl5ynoI", "[사순시기 묵상] 칠극 1. 교만을 이기는 겸손 — 마음의 일곱 가지 병을 치유하는 방법 / 서울대교구 사목국"),
    ("2LGYWXKRerw", "[사순시기 묵상] '사랑'에 관한 50가지 질문 — 코린토1서 13장 / 서울대교구 사목국"),
    ("5QxwTvWk94s", "재의 수요일 — 먼지에서 숨으로 (3분 뮤지컬) / 피앗스튜디오"),
    ("3X5Aty3y9oE", "광야의 유혹, 지금 당신에게 던지는 주님의 질문 — 사순 묵상 3분 뮤지컬 / 피앗스튜디오"),
    ("Rn2wYibxa10", "거룩한 변모 — 지금 당신에게 필요한 변화의 시간 (사순 묵상 3분 뮤지컬) / 피앗스튜디오"),
    ("CAJWgroCUd4", "어둠 속의 빛, 구원의 노래 — 사순 묵상 3분 뮤지컬 / 피앗스튜디오"),
    ("UBl4053s4Hk", "나는 부활이요 생명이다 — 라자로의 부활 (사순 묵상 3분 뮤지컬) / 피앗스튜디오"),
    ("TukNAdA8EGI", "'사순' 말이 좀 어렵죠? 사순의 뜻과 사순 시기의 의미 (김덕재 안드레아 신부) / cpbc"),
    ("KbAlJWnzmiM", "사순 시기는 왜 40일인가요? — 가톨릭은 상식이지! / cpbc"),
    ("qCi85USFUUg", "왜 사순 시기에는 대영광송, 알렐루야를 안 하나요? — 가톨릭은 상식이지! / cpbc"),
    ("OTyufAGXr2g", "사순 시기와 부활 대축일은 왜 매년 바뀌나요? — 가톨릭은 상식이지! / cpbc"),
    ("WzvNKYxsSpY", "성주간은 어떤 시기인가요? — 가톨릭은 상식이지! / cpbc"),
    ("NuGV3QPU6nQ", "사순 시기를 여는 재의 수요일 — 재의 의미는? / cpbc 뉴스"),
    ("DuGv1SeEfzs", "사순 시기에는 왜 단식을 하나요? / cpbc 뉴스"),
    ("DCzrRzrRxWQ", "사순특강 '나에게 돌아오너라' — 재의 수요일 (김재덕 베드로 신부) / 가톨릭신문"),
    ("wuBo3WVJUBc", "사순 묵상 — 우리 마음 어떻게 비울 수 있나요? (박재찬 신부, 왜관수도원) / 가톨릭신문"),
]
# 부활 시기 영상 — 재생목록에는 부활 시기 표시가 붙은 영상이 없어 같은 방법으로 모은다 (대축일 미사 중계·그해 강론 제외).
# 셋째 값이 있으면 그 축일에 맞춘 영상이다: 부활 대축일로부터 며칠째(0 = 부활 대축일, 7 = 자비 주일,
# 21 = 착한 목자 주일, 42 = 주님 승천 대축일(한국), 49 = 성령 강림 대축일)에 보여 주고, 다른 날에는 빼 둔다.
EXTRA_EASTER = [
    ("qiaGFMVDhCE", "주님 부활 대축일 날짜 계산법 — 부활절 날짜에 담긴 뒷이야기 / 미니다큐 가톨릭발전소"),
    ("W5pyaQmWQO4", "[주님 부활 대축일 특집] 알아두면 쓸데없는 '세계의 부활절 풍습' / 미니다큐 가톨릭발전소"),
    ("dsJbzr1Hdyc", "부활의 첫 증인 — 사도들의 사도, 성녀 마리아 막달레나 / 미니다큐 가톨릭발전소"),
    ("MyYLF69BR58", "예수 부활하셨도다 (Christus Resurrexit!) — 부활 3분 뮤지컬 / 피앗스튜디오"),
    ("xEgqJCFE0pM", "함께 걸어가자 (엠마오 가는 길) — 3분 뮤지컬 / 피앗스튜디오"),
    ("WG8mqJeQC6c", "부활 시기는 며칠 동안 이어지나요? — 가톨릭은 상식이지! / cpbc"),
    ("c9eD9mtna3k", "부활과 성탄 때만 팔일 축제를 지내는 이유 — 가톨릭은 상식이지! / cpbc", 3),
    ("0wXTSDOhnqA", "부활 시기에 제1독서로 신약성경을 읽는 이유 — 가톨릭은 상식이지! / cpbc"),
    ("UFgGjf_V3hY", "예수님의 아마포는 왜 부활의 상징이 되었나요? — 가톨릭은 상식이지! / cpbc"),
    ("5Nv__TXK9UA", "성령 강림 대축일은 어떤 날인가요? — 가톨릭은 상식이지! / cpbc", 48),
    ("7QJk2vKS0j0", "빛의 예식? 부활초 축복? 부활 성야를 쉽게 알려 드립니다 (김덕재 안드레아 신부) / cpbc", 1),
    ("bOF3mVwsTZI", "부활 시기 우리의 영성 — 오늘 다시 주님께 / cpbc"),
    ("aOByPSa9HJw", "주님이 함께하신다는 의미는? 주님 승천 대축일 — 오늘 다시 주님께 / cpbc", 42),
    ("q4tknZLl554", "하느님의 성령과 사랑 그리고 은총 — 성령 강림 대축일, 오늘 다시 주님께 / cpbc", 49),
    ("MHcKbxYqQLk", "기쁨의 축제 '부활 시기' 전례 — 제대로 알고 즐기기 / cpbc 뉴스"),
    ("I9Rwd8kuabo", "부활의 상징물에 담긴 의미는? / cpbc 뉴스"),
    ("jD7GC7_N1ZE", "'하느님의 자비 주일'의 의미는? / cpbc 뉴스", 6),
    ("APz8fZeAv6E", "주님 승천 대축일과 성령 강림 대축일은 어떤 축일인가요? / cpbc 뉴스", 41),
    ("SujfZdAq8AU", "부활 시기 묵상 — 기억: 예수님께서 해 주신 말씀 (명형진 신부) / 가톨릭신문"),
    ("fyCMZypDk-U", "주님 부활 대축일 — 우리는 왜 신앙생활을 하는가 (신은근 바오로 신부) / 가톨릭신문", 0),
    ("hficsJ0udZs", "부활 제2주일 — 저의 주님, 저의 하느님! 토마스 사도와 하느님의 자비 (신은근 바오로 신부) / 가톨릭신문", 7),
    ("7UmrUlqQzCM", "부활 제4주일 — 양들은 그를 따른다 (신은근 바오로 신부) / 가톨릭신문", 21),
    ("DXEPRq-ZiZU", "성령 강림 대축일 — 성령칠은의 의미 / 가톨릭신문", 47),
    ("F74MCeELXac", "부활 시기와 부활의 표징 — 교리상식 / 아씨시TV"),
]
# 성탄 시기 영상 (12/25 ~ 주님 세례 축일). 넷째 값이 있으면 그 축일에 맞춘 영상이다:
# (축일, 며칠 앞뒤) — christmas(12/25) · holyfamily(성가정) · marymother(1/1) · epiphany(주님 공현, 한국은 1/2~8 주일) · baptism(주님 세례).
EXTRA_CHRISTMAS = [
    ("ND6J88-7HDY", "성탄의 의미와 유래 / cpbc 뉴스", ('christmas', 0)),
    ("e0-2Zp0WeGs", "미켈란젤로의 「성가정」 — 예수, 마리아, 요셉의 성가정 축일 / 가톨릭튜브", ('holyfamily', 0)),
    ("g7OEVsW33-k", "천주의 성모 마리아 대축일과 한국 교회 / cpbc 뉴스", ('marymother', 0)),
    ("ODdcFjlbf74", "동방박사는 누구일까요? — 교리상식 / 아씨시TV", ('epiphany', -2)),
    ("cu-aA1YWKNs", "동방박사: The Magi — 황금, 유향, 몰약의 의미 (3분 뮤지컬) / 피앗스튜디오", ('epiphany', -1)),
    ("cFS_PVYvWm4", "주님 공현 대축일의 유래와 의미 / cpbc 뉴스", ('epiphany', 0)),
    ("gyybtno9-F0", "주님 공현 대축일 — 교리상식 / 아씨시TV", ('epiphany', 1)),
    ("dxfyFJXXdsc", "죄 없으신 예수님께서 세례를 받으신 이유는? 주님 세례 축일 / 가톨릭신문", ('baptism', -2)),
    ("KSbQwjExMCw", "주님 세례 축일 — 교리상식 / 아씨시TV", ('baptism', -1)),
    ("sdkN7Hjqajg", "주님 세례 축일과 세례성사 / cpbc 뉴스", ('baptism', 0)),
    ("VdAesmrkkG0", "크리스마스 구유 이야기 — 그레치오에서 시작된 성탄 구유의 유래와 참된 의미 / 미니다큐 가톨릭발전소"),
    ("ddvuhrFE6Ds", "[크리스마스 특집] 헨델의 「메시아」 숨은 이야기 / 미니다큐 가톨릭발전소"),
    ("NCDe2Ut-bPY", "「고요한 밤 거룩한 밤」 노래의 탄생 비화 / 미니다큐 가톨릭발전소"),
    ("-igtaORLO7w", "[크리스마스 특집] 오드리 헵번이 크리스마스이브에 아들에게 들려준 이야기 / 미니다큐 가톨릭발전소"),
    ("Z3j-M1UVN3g", "예수 성탄 대축일 — 교리상식 / 아씨시TV"),
    ("NUd1rOtzkg4", "성탄 시기 전례 — 교리상식 / 아씨시TV"),
    ("YPQfSZIO44M", "성탄 시기 전례 안내 / 가톨릭신문"),
    ("5WwqM2jCw-o", "성탄 시기에 관한 A to Z 궁금증 / cpbc 뉴스"),
    ("NNgWsHE9TZ8", "성탄 구유는 왜 만드는 건가요? — 가톨릭은 상식이지! / cpbc"),
    ("RWNZ6CYr0jk", "'놀라운 표징' — 성탄 구유 안에 담긴 진짜 메시지 / cpbc 뉴스"),
    ("3SZsg1T5Nqo", "[프란치스칸 ABC] 성탄 구유 이야기 / 작은형제회"),
    ("qiM5jLksrmQ", "이미 오신 예수님을 왜 또 기다릴까? 성탄의 기념과 재림의 희망 — 가톨릭은 상식이지! / cpbc"),
    ("c9eD9mtna3k", "부활과 성탄 때만 팔일 축제를 지내는 이유 — 가톨릭은 상식이지! / cpbc"),
    ("sf-_G9Cv6Fc", "성탄절과 의무 축일의 의미 / cpbc 뉴스"),
    ("RrLW5-8wwkU", "[주님 성탄 대축일] 함께 오신 날 — 아기 예수님 생일 축하해요! (2분 노래) / 피앗스튜디오"),
]
# 9월 순교자 성월 영상. 넷째 값이 있으면 그날에 맞춘 영상이다:
# (기준일, 며칠 앞뒤) — month(9/1, 순교자 성월 시작) · martyrs(9/20, 한국 순교자 대축일).
EXTRA_MARTYRS = [
    ("pXSztZUJ994", "9월은 왜 순교자 성월일까? — 교리상식 / 아씨시TV", ('month', 0)),
    ("XciieTGBxag", "도전! 가톨릭 퀴즈 — 내일은 한국 순교자 대축일, 퀴즈 풀고 미사 드리러 가자! / cpbc", ('martyrs', -1)),
    ("n-X7_3CQsaU", "[대축일] 성 김대건 안드레아 사제와 성 정하상 바오로와 동료 순교자들 — 한국 최초의 사제 김대건 안드레아 (애니메이션) / 바오로 애니",
     ('martyrs', 0)),
    ("V55OjKUMZbU", "오늘날의 순교의 의미 — 한국 순교자 대축일, 오늘 다시 주님께 / cpbc", ('martyrs', 1)),
    ("Ylq2bck2cTk", "[순교자 성월 묵상] 무명 순교자들을 기억하시나요? (이현수 신부) / 서울대교구 사목국"),
    ("rdQdz70ocY4", "땀의 순교자 최양업 신부, 당신이 몰랐던 24가지 사실 / 미니다큐 가톨릭발전소"),
    ("eFdZJBmHt0s", "한국의 순교 성인 — 가톨릭 영상 교리 31 / 한국천주교주교회의"),
    ("QHEpu7FiaVc", "한국 천주교회 — 가톨릭 영상 교리 03 / 한국천주교주교회의"),
    ("2gmlCAlbv80", "박해의 칼날 앞에서도 신앙을 증거한 한국교회 103위 성인 — 신앙선조들 이야기 ① / 가톨릭신문"),
    ("bAVJSYrtq6E", "수백 년의 시간을 넘어 124위 순교 복자를 기억하다 — 신앙선조들 이야기 ② / 가톨릭신문"),
    ("2a6c9ti79D4", "한국 최초의 사제, 김대건 안드레아 — 신앙선조들 이야기 ③ / 가톨릭신문"),
    ("MX3U37-NeLM", "한국의 두 번째 사제, 최양업 토마스 — 신앙선조들 이야기 ④ / 가톨릭신문"),
    ("VqyrXA9RPuk", "박해의 시대, 불꽃이 된 정하상 바오로 (3분 뮤지컬) / 피앗스튜디오"),
    ("UgiV-gMXiWE", "열세 살 순교자, 성 유대철 베드로 (애니메이션) / 바오로 애니"),
    ("bYUTQ_5ZH6c", "조선에서 가장 오래 선교한 성 다블뤼 안토니오 주교 — 피어라, 신앙의 꽃 / cpbc"),
    ("Dcfz04NEcDk", "103위 성인 가운데 가장 높은 관직에 올랐던 성 남종삼 요한 — 피어라, 신앙의 꽃 / cpbc"),
    ("fYfXUjpsDQk", "배교자에서 순교자로, 성 우세영 알렉시오 — 피어라, 신앙의 꽃 / cpbc"),
    ("EK0mJNPSuL8", "열여덟 살에 순교한 성 조윤호 요셉 — 피어라, 신앙의 꽃 / cpbc"),
    ("M_WU_e-w_VI", "여인의 몸으로 순교한 성녀 정정혜 엘리사벳 — 피어라, 신앙의 꽃 / cpbc"),
    ("va-WBFRamNM", "김대건 신부의 아버지, 성 김제준 이냐시오 — 피어라, 신앙의 꽃 / cpbc"),
    ("qPVz_5D8hIY", "자매 순교자, 성녀 김효임 골룸바와 성녀 김효주 아녜스 — 피어라, 신앙의 꽃 / cpbc"),
    ("ny1gqCS079Q", "이 땅에 신앙의 씨앗을 뿌린 성 모방 신부와 성 샤스탕 신부 — 피어라, 신앙의 꽃 / cpbc"),
    ("P3yydr4CCKQ", "목자를 구하려고 목숨 바친 양들 — 124위 순교열전 2회 / cpbc"),
    ("9RiU0QlR5FI", "성 김대건 안드레아, 바티칸 성 베드로 대성당에 우뚝 서다 / 가톨릭신문"),
    ("mKwAmN0dcOM", "김대건 신부님과 조선전도 / 가톨릭신문"),
    ("b5lNNIlzGgo", "유흥식 라자로 대주교에게 물었습니다 — 저에게 김대건 신부님은? / cpbc"),
    ("3MIl3u_WRLs", "103위 성인화, 36년 만에 완성되다 / cpbc 뉴스"),
    ("i4A1Dnx16NU", "한국의 성지 — 서소문 성지 / cpbc"),
    ("W68tS2z7658", "한국의 성지 — 새남터 성지 / cpbc"),
    ("RycdNRiSprE", "한국의 성지 — 절두산 성지 / cpbc"),
    ("QiKBxd7TNhA", "순교자가 누구게? 순교자들을 기억하는 날 — 말씀찐친 / 인천교구 청소년사목국"),
    ("7f0It_dgniE", "순교자 성월 기도 — 한국 순교자들을 위한 기도 / 제이슨티비"),
    ("8X3VIPS4j_I", "귀천 (순교자의 기도) — 생활성가 MV / 열일곱이다"),
    ("KksAuWcMFNk", "차라리 — 정약종 아우구스티노의 순교 (순교자 성월 특송) / 야훼이레"),
    ("6f8N2jwhgpo", "순교자 찬가 — 가톨릭 성가 283번 / Hymns Catholic"),
    ("IqWEqFL2Haw", "병인 순교자 노래 — 가톨릭 성가 289번, 대전교구 사제들 깐또레스 / 천주교대전교구"),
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
    if CHRISTMAS_RE.search(title):
        return "christmas"
    if EASTER_RE.search(title):
        return "easter"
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


# 축일이 정해진 영상 — 그 축일에만 보여 준다 (MM-DD)
FEAST_DAYS = {
    "01-17": "y4LAfzlqtEc",  # 성 안토니오 아빠스
    "01-25": "UAJDFPEcH90",  # 성 바오로 사도의 회심
    "05-01": "LKwEC-zgDGk",  # 성모성월 특집
    "07-22": "dsJbzr1Hdyc",  # 성녀 마리아 막달레나
    "08-10": "Xy8UeZ2zhMg",  # 성 라우렌시오
    "09-29": "_TRk816LxS8",  # 성 미카엘·가브리엘·라파엘 대천사
    "10-09": "i3tHmwTGnpE",  # 성 디오니시오
    "11-01": "w71sqhmwDJE",  # 핼러윈과 모든 성인 대축일
}
SCHEDULE_DAYS = 60   # 상영표를 며칠 앞까지 짜 둘지


def easter_of(year: int) -> date:
    a, b, c = year % 19, year // 100, year % 100
    h = (19 * a + b - b // 4 - (b - (b + 8) // 25 + 1) // 3 + 15) % 30
    w = (32 + 2 * (b % 4) + 2 * (c // 4) - h - c % 4) % 7
    m = (a + 11 * h + 22 * w) // 451
    n = h + w - 7 * m + 114
    return date(year, n // 31, n % 31 + 1)


def season_of(d: date):
    """그날의 시기 묶음 이름과 시기가 시작한 날. 시기 영상이 없는 때는 (None, None).

    시작일은 liturgy-lib.js 의 seasonAt 과 같다. 9월은 순교자 성월로 친다.
    """
    if d.month == 9:
        return "martyrs", date(d.year, 9, 1)
    if d.month == 1:   # 성탄 시기는 주님 세례 축일까지
        epiphany = next(x for x in (date(d.year, 1, n) for n in range(2, 9)) if x.weekday() == 6)
        baptism = epiphany + timedelta(1 if epiphany.day >= 7 else 7)
        return ("christmas", date(d.year - 1, 12, 25)) if d <= baptism else (None, None)
    christmas = date(d.year, 12, 25)
    if d >= christmas:
        return "christmas", christmas
    advent = christmas - timedelta(christmas.isoweekday() + 21)
    if d >= advent:
        return "advent", advent
    easter = easter_of(d.year)
    if easter <= d < easter + timedelta(50):
        return "easter", easter
    if easter - timedelta(46) <= d < easter:
        return "lent", easter - timedelta(46)
    return None, None


def build_schedule(groups: dict, prev: dict, today: date):
    """날짜별 상영표와 '영상별 마지막으로 나온 날'을 만든다.

    ① 축일 영상은 그 축일에, ② 시기 영상은 그 시기가 시작되면 한 편씩,
    ③ 나머지 날은 일반 영상 — 언제나 한 번도 안 나온 것이 먼저고, 그다음은 나온 지 오래된 것부터.
    """
    own = {k: [x for x in v if not x.get("extra")] for k, v in groups.items()}
    by_id = {x["videoId"]: x for v in own.values() for x in v}
    shown = dict(prev.get("shown", {}))
    fixed = {}   # 이미 지나간 날과 오늘은 그대로 둔다
    for e in prev.get("schedule", []):
        if e["date"] <= today.isoformat():
            shown[e["videoId"]] = max(shown.get(e["videoId"], ""), e["date"])
            if e["videoId"] in by_id:
                fixed[e["date"]] = e["videoId"]

    last = dict(shown)   # 앞날까지 이어서 셈하기 위한 사본
    feast_ids = set(FEAST_DAYS.values())

    def oldest(items):   # 같은 날짜(한 번도 안 나옴 포함)면 재생목록 순서, 곧 새 영상부터
        return min(items, key=lambda x: last.get(x["videoId"], ""))["videoId"] if items else None

    schedule = []
    for i in range(SCHEDULE_DAYS):
        d = today + timedelta(i)
        ds = d.isoformat()
        vid = fixed.get(ds)
        if not vid:
            vid = FEAST_DAYS.get(ds[5:])
            vid = vid if vid in by_id else None
        if not vid:
            key, start = season_of(d)
            if key:
                vid = oldest([x for x in own[key] if last.get(x["videoId"], "") < start.isoformat()])
        if not vid:
            vid = oldest([x for x in own["general"] if x["videoId"] not in feast_ids])
        if not vid:
            continue
        last[vid] = ds
        schedule.append({"date": ds, "videoId": vid, "title": by_id[vid]["title"], "url": by_id[vid]["url"]})
    return schedule, dict(sorted(shown.items(), key=lambda kv: kv[1]))


def main() -> int:
    try:
        items = fetch_playlist()
        if not items:
            raise ValueError("영상을 하나도 찾지 못했습니다.")
    except Exception as e:
        print("catholic_factory fetch/parse failed:", e, file=sys.stderr)
        return 1

    groups = {"martyrs": [], "lent": [], "advent": [], "christmas": [], "easter": [], "general": []}
    for it in items:
        groups[it["group"]].append({"title": it["title"], "videoId": it["videoId"], "url": it["url"]})
    for key, extra in (("advent", EXTRA_ADVENT), ("lent", EXTRA_LENT), ("christmas", EXTRA_CHRISTMAS),
                       ("easter", EXTRA_EASTER), ("martyrs", EXTRA_MARTYRS)):
        have = {it["videoId"]: it for it in groups[key]}
        for vid, title, *more in extra:
            if vid in have:
                have[vid]["title"] = title   # 재생목록 영상이면 다듬은 짧은 제목으로 보여 준다
            else:
                # 다른 채널 영상: 미니다큐 카드는 가톨릭발전소 영상만 보여 주므로 지금은 쓰지 않는다 (extra 표시)
                item = {"title": title, "videoId": vid, "url": f"https://www.youtube.com/watch?v={vid}", "extra": True}
                if more and isinstance(more[0], int) and key == "advent":
                    item["week"] = more[0]   # 대림 제몇 주에 보여 줄 영상
                elif more and isinstance(more[0], int):
                    item["day"] = more[0]   # 부활 대축일로부터 며칠째에 보여 줄 영상
                elif more and isinstance(more[0], tuple):
                    item["feast"], item["off"] = more[0]   # 기준 축일(성탄 시기·순교자 성월)과 며칠 앞뒤
                groups[key].append(item)

    try:
        prev = json.loads(OUT.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        prev = {}
    schedule, shown = build_schedule(groups, prev, datetime.now(KST).date())

    data = {
        "updated": datetime.now(KST).strftime("%Y-%m-%d %H:%M"),
        "source": PLAYLIST_URL,
        "count": len(items),
        # 화면은 이 상영표에서 오늘 날짜의 영상을 보여 준다. shown 은 영상별 마지막으로 나온 날.
        "schedule": schedule,
        "shown": shown,
        "groups": groups,
        # 사순 금요일 십자가의 길 — 화면이 이 순서로 이어 보기 주소(watch_videos)를 만든다.
        "stations": {"title": "예수님과 함께 걷는 십자가의 길", "by": "서울대교구 사목국",
                     "ids": STATIONS_OF_CROSS},
    }

    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")

    print("saved:", OUT)
    for key in ("martyrs", "lent", "advent", "christmas", "easter", "general"):
        print(f"  {key}: {len(groups[key])}개")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
