"""받은 공문·고지서 쉽게 풀기(수신자 쪽 보조 기능). 정규식 추출만 하므로 같은 입력·같은 기준일이면 결과가 같다.

v0.1.2(독립 심사 v2 반영): 연도 없는 날짜는 기준일에 가장 가까운 해로 보고 '연도 추정'을 밝힌다(12월 고지서의
'1월 31일까지'를 지난 날짜로 잘못 알리지 않음). 'OO부터'는 시작일. 달력에 없는 날짜는 '없는 날짜'로 알린다.
영어 날짜(December 31, 2026)도 읽는다. 어려운 말 풀이는 국립국어원 다듬은 말과 이 도구 약어표에 있는 말만 싣는다.

v0.1.3(실제 공개 가정통신문·안내문 12건 손 검수, 2026-12-10): '3월 30일(월) 09시부터'처럼 시각이 붙은 시작일,
'신청기간' 같은 짧은 제목 줄 아래의 기한, '2026. 6. 15. ~ 12. 31.'처럼 연도 없는 끝날(시작일의 해를 따름)을 바로 읽는다.
기한 표시 없는 날짜는 '다른 날짜'로 카드에 싣고, '2026-2027절기'를 전화번호로, '담당자의 확인서'를 문의처로 잡지 않는다.
긴 줄을 줄일 때 잘린 전화번호·금액은 뒤에 붙인다. '링크'·'대하여'처럼 뜻이 갈리는 말은 풀지 않는다.
"""
from __future__ import annotations

import datetime as dt
import re

from .format_rules import real_date
from .words import SENSE_SPLIT, ACCEPTED_LOANWORDS, BASE_ACRONYMS, check_latin, check_words

# 받는 사람(국민)에게는 풀이가 오히려 낯선 일상 외래어 묶음(예: '모바일 앱'→'이동통신 앱'). 모든 낱말이
# 일상 외래어면 받는 쪽 풀이에서 뺀다. 보내는 쪽 검사(check_official_document)는 그대로(2026-12-09 빌더 실측 반영).
EVERYDAY_PARTS = ACCEPTED_LOANWORDS | {"앱"}
KST = dt.timezone(dt.timedelta(hours=9))
EMPTY_MSG = "문서가 비었습니다. 받은 안내문·고지서의 글을 붙여 넣어 주세요."
BASE_DATE_HELP = "기준일은 'YYYY-MM-DD'(예: 2026-12-15) 또는 2026/12/15·2026.12.15·20261215 형식으로 넣어 주세요."


def _everyday(word: str) -> bool:
    return all(p in EVERYDAY_PARTS for p in word.split())


RE_FULL = re.compile(r"(?<![\d.\-])((?:19|20)\d{2})\s*[.\-/년]\s*(\d{1,2})\s*[.\-/월]\s*(\d{1,2})(?!\d)(?![\-/]\d)\s*일?\.?")
RE_MD = re.compile(r"(?<![\d.])(\d{1,2})\s*[.월]\s*(\d{1,2})\s*[.일](?!\d)")
_MONTHS = ("january february march april may june july august september october november december").split()
_MON_ALT = "|".join([m.capitalize() for m in _MONTHS] + ["Jan", "Feb", "Mar", "Apr", "Jun", "Jul", "Aug", "Sept",
                                                         "Sep", "Oct", "Nov", "Dec"])
RE_EN_MDY = re.compile(rf"\b({_MON_ALT})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?\b(?:,?\s*((?:19|20)\d{{2}}))?", re.I)
RE_EN_DMY = re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+({_MON_ALT})\.?,?\s+((?:19|20)\d{{2}})\b", re.I)
DEADLINE_CUE = re.compile(r"까지|기한|마감|이내|납부|제출|신청|접수\s*기간|\b(?:by|until|due|deadline|no later than)\b", re.I)
# v0.1.5(독립 심사 3차): 지난 사실의 날짜(신청일·발급일·부과일 등)와 기산일은 기한이 아니다. 생년월일은 카드에 싣지 않는다.
FACT_BEFORE = re.compile(r"(?:(?:신청|접수|결정|처분|발급|발행|고지|통지|작성|시행|부과|위반|교부|송달|수령|등록)\s*(?:일자|일시|일)"
                         r"|(?:납부|신청|접수)하신\s*(?:날짜|날|일자))\s*[:：]?\s*\(?\s*$")
BIRTH_BEFORE = re.compile(r"(?:생년월일|출생일?)\s*[:：]?\s*\(?\s*$")
FACT_AFTER = re.compile(r"\s*(?:\([^)\n]{1,6}\))?\s*(?:(?:접수|신청|발급|결정|부과|작성|발행|통지|시행)\s*\)"
                        r"|\)?\s*(?:로부터|부터|이후|후)\s*\d+\s*(?:일|개월|주일?|년)(?!\d))")
DUE_AFTER = re.compile(r"\s*(?:\([^)\n]{1,15}\))?\s*(?:(?:오전|오후)?\s*\d{1,2}\s*(?:시(?:\s*\d{1,2}\s*분)?|:\d{2}))?\s*까지")
# 상대 기한('받은 날부터 30일 이내')은 날짜를 계산하지 않고 원문 줄을 그대로 싣는다. 서류 발급 시점 조건은 기한이 아니다.
RE_RELATIVE = re.compile(r"(?:부터|후|이후|다음\s*날)\s*\d+\s*(?:일|개월|주일?|년)\s*(?:이내|내에|안에)")
RELATIVE_NOT = re.compile(r"(?:이내|내에|안에)(?:에)?\s*(?:에\s*)?(?:발급|촬영|발행|작성|교부)")
RELATIVE_TAIL = "(원문 그대로 — 기준 날짜를 원문에서 확인)"
RELATIVE_MAX = 3
# 연도 없는 '12.31(목)까지'·'12/31까지', 두 자리 연도('26. 12. 31.), 'N월 말일까지'
_WD = r"\(\s*[월화수목금토일](?:요일)?\s*\)"
_TM = r"(?:(?:오전|오후)?\s*\d{1,2}\s*(?:시(?:\s*\d{1,2}\s*분)?|:\d{2}))"
RE_MD_BARE = re.compile(rf"(?<![\d.,/\-])(\d{{1,2}})\s*[./]\s*(\d{{1,2}})(?![\d./])\s*\(\s*([월화수목금토일])(?:요일)?\s*\)")
LINE_CUE = re.compile(r"납기일|납기\s*[:：]|납기\s*내")  # 같은 줄의 날짜에만 쓰는 단서('납기 후'는 아님)
WEEKDAYS = "월화수목금토일"
WEEKDAY_YEAR_SPAN = 365
BARE_DUE_AFTER = re.compile(rf"\s*{_WD}\s*{_TM}?\s*까지")
BARE_DUE_BEFORE = re.compile(r"(?:납기일|납부\s*기한|기한|마감일?|납기\s*내(?:\s*금액)?|납기)\s*(?:은|는)?\s*[:：]?\s*\(?\s*$")
FRACTION_AFTER = re.compile(rf"\s*{_WD}\s*(?:이상|이하|초과|미만|찬성)")
RE_YY = re.compile(r"(?<![\d.'’vV])(?:['’](\d{2})\s*\.\s*(\d{1,2})\s*\.\s*(\d{1,2})(?!\d)\s*\.?"
                   r"|(\d{2})\s*\.\s*(\d{1,2})\s*\.\s*(\d{1,2})\s*\.(?!\d))")
YY_NOT_BEFORE = re.compile(r"(?:버전|version|ver\.?)\s*$", re.I)
ITEM_DAYS = re.compile(r"\s*\d{1,2}\s*\.\s*\d{1,2}\s*일\s*(?:이내|내에|안에|간|동안|이상|전|후|마다)")  # 줄 첫머리 '3. 30일 이내' — 항목 번호 + N일
RE_YY_KO = re.compile(r"(?<!\d)['’]?(\d{2})\s*년\s*(\d{1,2})\s*월\s*(\d{1,2})\s*일")
RE_MONTH_END = re.compile(r"(?:(?<!\d)((?:19|20)\d{2})\s*년\s*)?(?:(?<!\d)(\d{1,2})\s*월|(이달|이번\s*달))\s*말일?(?=\s*까지)")
YEAR_WORD = re.compile(r"(내년|명년|다음\s*해|올해|금년|작년|지난해)\s*$")
YEAR_WORD_OFFSET = {"내년": 1, "명년": 1, "다음해": 1, "올해": 0, "금년": 0, "작년": -1, "지난해": -1}
RANGE_END_WINDOW = 60
TAIL_WINDOW = 64  # 날짜 뒤 꼬리(요일·시각·'까지')를 보는 범위 — 긴 공백 줄에서 정규식이 폭주하지 않게
YY_BACK, YY_AHEAD = 3, 10  # 두 자리 연도로 읽는 범위(기준 연도 -3 ~ +10)
TIME_TAIL = re.compile(r"\s*(?:오전|오후|낮|밤|저녁)?\s*\d{1,2}\s*(?::\d{2}|시)")
OPEN_RANGE = re.compile(rf"\s*(?:\([^)\n]{{1,15}}\))?\s*{_TM}?\s*[~～∼]\s*(?=[가-힣])")
# 문의처: 전화번호 꼴만. 계좌·전자납부·고시·문서 번호 줄은 뺀다.
NOT_CONTACT = re.compile(r"계좌|예금주|전자\s*납부\s*번호")  # 이 줄의 숫자 묶음은 전화번호가 아님
ACCOUNT_BEFORE = re.compile(r"(?:농협|국민|신한|우리|하나|기업|우체국|새마을(?:금고)?|수협|신협|카카오(?:뱅크)?|토스(?:뱅크)?|케이(?:뱅크)?"
                            r"|은행|부산|대구|경남|광주|전북|제주|산업|씨티|SC제일|계좌(?:번호)?)\s*[:：]?\s*$")
REF_NUMBER = re.compile(r"사업자\s*등록\s*번호|고시\s*제|문서\s*번호|납부\s*번호|고지\s*번호|관리\s*번호")
STRICT_PHONE = re.compile(r"(?<![\d\-])(?:0\d{1,2}-\d{3,4}-\d{4}|\(0\d{1,2}\)\s*\d{3,4}-\d{4}|1[5689]\d{2}-\d{4})(?![\d\-])")
MAX_CHARS = 100_000
TOO_LONG_MSG = f"문서가 너무 깁니다(상한 {MAX_CHARS:,}자). 받은 안내문·고지서 한 건의 글만 붙여 넣어 주세요."
CARD_DUE_MAX, CARD_DOC_MAX, CARD_CONTACT_MAX = 12, 20, 10  # 카드에 싣는 항목 수(넘으면 '외 N' 표시)
LIST_MAX = 50  # 반환 목록 상한
SCAM_LINK = re.compile(r"(?:bit\.ly|han\.gl|me2\.do|vo\.la|url\.kr|zrr\.kr|buly\.kr|tinyurl\.com|t\.co|is\.gd|goo\.gl)/", re.I)
SCAM_WORD = re.compile(r"납부|미납|환급|과태료|범칙금|입금|계좌|압류|체납|택배|반송|주소\s*확인|결제")
CAUTION = ("주의: 문자로 온 납부·환급·택배 안내는 기관을 사칭한 것일 수 있습니다. "
           "문자 속 주소나 전화번호 대신 기관 대표 번호나 공식 누리집에서 확인하세요.")
# 시작일: 'X부터', 'X(월) 09시 ~ Y', 'X(수, 14:00 ~) - Y'처럼 뒤에 다른 날짜·시각이 이어지는 범위의 앞쪽.
START_AFTER = re.compile(
    r"\s*(?:\([^)\n]{1,15}\))?\s*(?:(?:오전|오후)?\s*\d{1,2}\s*(?:시(?:\s*\d{1,2}\s*분)?|:\d{2}))?\s*"
    r"(?:부터|[~～∼\-–]\s*[\d'’]|from\b)", re.I)
HEADING_MAX = 20  # '신청기간', '신청서 접수'처럼 다음 줄 날짜의 뜻을 정하는 짧은 제목 줄
RE_MONEY = re.compile(r"(?<![\d,])(\d{1,3}(?:,\d{3})+|\d+)[ \t]*(만[ \t]*)?원")
RE_PHONE = re.compile(r"(?<!\d)(0\d{1,2}-\d{3,4}-\d{4}|1\d{3}-\d{4}|\d{3,4}-\d{4})(?!\d)")
DOC_CUE = re.compile(r"(제출\s*서류|구비\s*서류|준비물|필요\s*서류|지참)")
CONTACT_CUE = re.compile(r"(문의|담당\s*[:：]|연락처|☎|상담\s*센터|콜\s*센터)")
YEAR_RANGE = re.compile(r"^(?:19|20)\d{2}-(?:19|20)\d{2}$")  # '2026-2027절기'는 전화번호가 아님
DOC_LIST_HEAD_MAX = 20  # 이 길이 이하의 단서 줄('○준비물', '제출 서류')만 아래 목록을 함께 싣는다


LINE_CLIP = 80  # 카드에 옮기는 원문 줄 길이
CLIP_KEEP_MAX = 3  # 잘린 뒤쪽에서 되살려 붙이는 전화번호·금액 수


def _clip(line: str, keep: list[str]) -> str:
    """원문 줄을 줄이되, 잘린 뒤쪽에 있던 전화번호·금액은 '… '뒤에 그대로 붙인다."""
    head = line.strip()
    if len(head) <= LINE_CLIP:
        return head
    cut = head[:LINE_CLIP]
    lost = [k for k in dict.fromkeys(keep) if k not in cut]
    more = f" 외 {len(lost) - CLIP_KEEP_MAX}개" if len(lost) > CLIP_KEEP_MAX else ""
    return cut + (" … " + " / ".join(lost[:CLIP_KEEP_MAX]) + more if lost else "")


def _phones(line: str) -> list[str]:
    """줄 안의 전화번호. 계좌·전자납부번호처럼 '-숫자'가 더 이어지는 묶음의 일부, '제2026-1234호'는 뺀다."""
    out = []
    for m in RE_PHONE.finditer(line):
        s, e = m.span()
        if YEAR_RANGE.match(m.group(0)) or line[max(0, s - 1):s] in ("-", "제") or re.match(r"-\d|\s*호", line[e:e + 3]):
            continue
        out.append(m.group(0))
    return out


def _has_phone(line: str) -> bool:
    return bool(_phones(line))


def _is_contact(line: str) -> bool:
    if CONTACT_CUE.search(line):
        return True  # '문의 126'처럼 단서가 있는 줄은 그대로 싣는다
    if not _phones(line):
        return False
    if NOT_CONTACT.search(line):  # 계좌 줄이라도 계좌번호가 아닌 전화번호 꼴이 있으면 문의처
        return any(not ACCOUNT_BEFORE.search(line[max(0, m.start() - 10):m.start()]) for m in STRICT_PHONE.finditer(line))
    return not REF_NUMBER.search(line) or bool(STRICT_PHONE.search(line))


def _kst_today() -> dt.date:
    return dt.datetime.now(KST).date()


def parse_base_date(value: str | None) -> dt.date:
    """'2026-12-15', '2026/12/15', '2026.12.15', '2026. 12. 15.', '20261215'을 받는다. 그 밖은 ValueError."""
    if value is not None and not isinstance(value, str):
        value = str(value)  # 20261215처럼 숫자로 들어온 경우
    if not value or not value.strip():
        return _kst_today()
    v = value.strip()
    m = re.fullmatch(r"((?:19|20)\d{2})\s*[-/.년]\s*(\d{1,2})\s*[-/.월]\s*(\d{1,2})\s*[.일]?", v) \
        or re.fullmatch(r"((?:19|20)\d{2})(\d{2})(\d{2})", v)
    day = real_date(int(m.group(1)), int(m.group(2)), int(m.group(3))) if m else None
    if day is None:
        raise ValueError(f"기준일 '{value}'을(를) 읽을 수 없습니다. {BASE_DATE_HELP}")
    return day


def _nearest_year(base: dt.date, month: int, day: int) -> dt.date | None:
    """연도 없는 월·일: 기준일 앞뒤 해 중 기준일에 가장 가까운 날짜(같으면 앞으로 올 날짜)."""
    years = range(base.year - 1, base.year + 2) if (month, day) != (2, 29) else range(base.year - 4, base.year + 5)
    cands = [d for y in years if (d := real_date(y, month, day))]  # 2월 29일은 가까운 윤년
    if not cands:
        return None
    return min(cands, key=lambda d: (abs((d - base).days), d < base))


def _range_start_before_end(line: str, pos: int, base: dt.date, start: dt.date) -> dt.date:
    """'1.1. ~ 12.31.'처럼 연도 없는 범위의 시작일이 끝날보다 뒤로 추정되면 한 해 앞으로 당긴다."""
    stop = pos + RANGE_END_WINDOW  # 범위의 끝날은 바로 뒤에 온다(긴 줄에서 줄 끝까지 훑지 않게)
    cands = [m for m in (RE_FULL.search(line, pos, stop), RE_MD.search(line, pos, stop)) if m]
    if not cands:
        return start
    nxt = min(cands, key=lambda m: m.start())
    if nxt.re is RE_FULL:
        end = real_date(int(nxt.group(1)), int(nxt.group(2)), int(nxt.group(3)))
    else:
        end = _nearest_year(base, int(nxt.group(1)), int(nxt.group(2)))
    if end is not None and start > end:
        return real_date(start.year - 1, start.month, start.day) or start
    return start


def _month_no(name: str) -> int:
    key = name.lower()[:3]
    return [m[:3] for m in _MONTHS].index(key) + 1


def _is_start(line: str, end: int) -> bool:
    """날짜 뒤가 범위의 시작 꼴인가. '14:00~16:00' 같은 시각 범위는 날짜 범위가 아니다. '~ 선착순 마감'은 시작."""
    stop = end + TAIL_WINDOW
    m = START_AFTER.match(line, end, stop)
    if not m:
        return bool(OPEN_RANGE.match(line, end, stop))
    g = m.group(0)
    if g.rstrip().endswith(("부터", "from", "FROM", "From")):
        return True
    cut = max(g.rfind(c) for c in "~～∼-–")
    had_time = bool(re.search(r"\d\s*시|:\d{2}", g[:cut]))
    return not (had_time and TIME_TAIL.match(line, end + cut + 1, stop))


def _fact_kind(line: str, start: int, end: int) -> str | None:
    """'birth'(생년월일 — 싣지 않음) | 'fact'(신청일·발급일·기산일 — 기한 아님) | None."""
    before = line[max(0, start - 16):start]
    if BIRTH_BEFORE.search(before):
        return "birth"
    stop = end + TAIL_WINDOW
    if DUE_AFTER.match(line, end, stop):
        return None
    if FACT_BEFORE.search(before) or FACT_AFTER.match(line, end, stop):
        return "fact"
    return None


def _date_entry(line: str, end: int, cue: bool, base: dt.date, day: dt.date | None, raw: str,
                inferred: bool, shown: str | None = None) -> dict | None:
    kind = _fact_kind(line, end - len(raw), end)
    if kind == "birth":
        return None
    is_start = _is_start(line, end)
    entry = {"date": day.isoformat() if day else raw.strip(), "d_day": (day - base).days if day else None,
             "is_deadline": cue and not is_start and kind is None,
             "line": shown if shown is not None else line.strip()[:80], "year_inferred": inferred}
    if day is None:
        entry["invalid"] = True
        entry["note"] = "달력에 없는 날짜(발신 기관에 확인 필요)"
    elif inferred:
        entry["note"] = f"연도가 없어 기준일에 가장 가까운 {day.year}년으로 봄"
    if is_start:
        entry["role"] = "시작일"
    return entry


def _yearless(line: str, start: int, base: dt.date, month: int, day: int) -> dt.date | None:
    """연도 없는 월·일: '내년·올해·작년'이 바로 앞에 있으면 그 해, 아니면 기준일에 가장 가까운 해(v0.1.4와 같음)."""
    w = YEAR_WORD.search(line[max(0, start - 8):start])
    if w:
        return real_date(base.year + YEAR_WORD_OFFSET[re.sub(r"\s+", "", w.group(1))], month, day)
    return _nearest_year(base, month, day)


def _weekday_year(base: dt.date, month: int, day: int, weekday: str) -> dt.date | None:
    """요일이 붙은 연도 없는 날짜: 기준 연도 -1~+1 중 요일이 맞는 해(여럿이면 기준일에 가장 가까운 날). 없으면 None."""
    want = WEEKDAYS.index(weekday)
    cands = [d for y in range(base.year - 1, base.year + 2) if (d := real_date(y, month, day)) and d.weekday() == want
             and abs((d - base).days) <= WEEKDAY_YEAR_SPAN]  # 요일 오타를 믿고 먼 해로 넘기지 않는다
    return min(cands, key=lambda d: (abs((d - base).days), d < base)) if cands else None


def _nearest_month_end(base: dt.date, month: int) -> dt.date | None:
    cands = [d for y in range(base.year - 1, base.year + 2) if (d := _month_last(y, month))]
    return min(cands, key=lambda d: (abs((d - base).days), d < base)) if cands else None


def _month_last(year: int, month: int) -> dt.date | None:
    if not 1 <= month <= 12:
        return None
    nxt = dt.date(year + (month == 12), month % 12 + 1, 1)
    return nxt - dt.timedelta(days=1)


def _deadlines(text: str, base: dt.date) -> list[dict]:
    found: list[dict | None] = []
    prev = ""
    relative: list[str] = []
    for line in text.split("\n"):
        # 이 줄에 단서가 없어도 바로 위 짧은 제목 줄('신청기간')에 있으면 그 기간의 날짜로 본다.
        general = bool(DEADLINE_CUE.search(line)) or (len(prev) <= HEADING_MAX and bool(DEADLINE_CUE.search(prev)))
        line_only = not general and bool(LINE_CUE.search(line))  # '납기일 2026.12.25'처럼 이 줄에만 있는 단서

        def label_before(s: int) -> bool:
            return bool(BARE_DUE_BEFORE.search(line[max(0, s - 14):s]))

        def cue_at(s: int) -> bool:  # '납기' 단서는 바로 뒤의 날짜 하나에만
            return general or (line_only and label_before(s))

        def strict_at(s: int, e: int) -> bool:  # 새로 읽는 표기는 '까지'가 바로 뒤에 붙거나 기한 낱말 바로 뒤일 때만 기한
            return bool(DUE_AFTER.match(line, e, e + TAIL_WINDOW)) or label_before(s)

        if line.strip():
            prev = line.strip()
        shown = line.strip()[:80]  # 줄마다 한 번만(긴 줄에서 느려지지 않게)
        if RE_RELATIVE.search(line) and not RELATIVE_NOT.search(line) and shown not in relative:
            relative.append(shown)
        mask = bytearray(len(line))  # 이미 날짜로 읽은 자리

        def free(s: int, e: int) -> bool:
            return not any(mask[s:e])

        def take(s: int, e: int) -> None:
            mask[s:e] = b"\x01" * (e - s)

        starts: list[tuple[int, dt.date]] = []  # 이 줄의 범위 시작일(끝 위치, 날짜)

        for m in RE_FULL.finditer(line):
            take(*m.span())
            starts = [st for st in starts if st[0] > m.start()]  # 연도 있는 끝날로 닫힌 범위의 시작일은 버림
            if _is_start(line, m.end()) and (sd := real_date(int(m.group(1)), int(m.group(2)), int(m.group(3)))):
                starts.append((m.end(), sd))
            day = real_date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            found.append(_date_entry(line, m.end(), cue_at(m.start()), base, day, m.group(0), False, shown))
        for rx in (RE_YY, RE_YY_KO):  # 두 자리 연도: 기준 연도 근처일 때만
            for m in rx.finditer(line):
                yy, mo_, dd = [g for g in m.groups() if g is not None]
                year = 2000 + int(yy)
                if not free(*m.span()) or not base.year - YY_BACK <= year <= base.year + YY_AHEAD:
                    continue
                if YY_NOT_BEFORE.search(line[max(0, m.start() - 10):m.start()]):
                    continue  # '버전 25.3.1.'
                day = real_date(year, int(mo_), int(dd))
                if day is None:
                    continue
                take(*m.span())
                if _is_start(line, m.end()):
                    starts.append((m.end(), day))
                found.append(_date_entry(line, m.end(), strict_at(*m.span()), base, day, m.group(0), False, shown))
        for m in RE_MONTH_END.finditer(line):  # 'N월 말일까지', '이달 말까지'
            if not free(*m.span()):
                continue
            if m.group(3):
                day, inferred = _month_last(base.year, base.month), True
            elif m.group(1):
                day, inferred = _month_last(int(m.group(1)), int(m.group(2))), False
            else:
                mo = int(m.group(2))
                w = YEAR_WORD.search(line[max(0, m.start() - 8):m.start()])
                if w and 1 <= mo <= 12:
                    day = _month_last(base.year + YEAR_WORD_OFFSET[re.sub(r"\s+", "", w.group(1))], mo)
                else:
                    day = _nearest_month_end(base, mo)  # 가장 가까운 해(지났으면 '연도 확인'이 붙는다)
                inferred = True
            if day is None:
                continue
            take(*m.span())
            found.append(_date_entry(line, m.end(), True, base, day, m.group(0), inferred, shown))
        for m in RE_EN_DMY.finditer(line):
            if free(*m.span()):
                take(*m.span())
                day = real_date(int(m.group(3)), _month_no(m.group(2)), int(m.group(1)))
                found.append(_date_entry(line, m.end(), cue_at(m.start()), base, day, m.group(0), False, shown))
        for m in RE_EN_MDY.finditer(line):
            if not free(*m.span()):
                continue
            take(*m.span())
            mo, d = _month_no(m.group(1)), int(m.group(2))
            if m.group(3):
                found.append(_date_entry(line, m.end(), cue_at(m.start()), base, real_date(int(m.group(3)), mo, d), m.group(0),
                                         False, shown))
            elif (day := _nearest_year(base, mo, d)) is not None:
                found.append(_date_entry(line, m.end(), cue_at(m.start()), base, day, m.group(0), True, shown))
        for m in RE_MD.finditer(line):
            if not free(*m.span()):
                continue
            take(*m.span())
            if not line[:m.start()].strip() and "월" not in m.group(0) and ITEM_DAYS.match(line):
                continue  # 줄 첫머리 '3. 30일 이내에'는 항목 번호 + 30일
            mo, d = int(m.group(1)), int(m.group(2))
            before = [st for st in starts if st[0] <= m.start()]
            prior = [before[-1][1]] if before else []
            if before:
                starts.remove(before[-1])  # 시작일은 바로 다음 날짜(그 범위의 끝날) 하나에만 쓴다
            is_start = _is_start(line, m.end())
            day = _yearless(line, m.start(), base, mo, d)
            if day is not None and prior:  # '2026. 6. 15. ~ 12. 31.'의 끝날은 시작일의 해(넘어가면 다음 해)
                day = real_date(prior[-1].year, mo, d) or day
                if day < prior[-1]:
                    day = real_date(prior[-1].year + 1, mo, d) or day
            ranged = bool(prior)
            if day is not None and is_start:
                day = _range_start_before_end(line, m.end(), base, day)
                starts.append((m.end(), day))
            if day is None:
                if "월" in m.group(0):  # '13월 45일'처럼 글자로 쓴 없는 날짜만 알림('1. 2.' 같은 번호는 무시)
                    found.append(_date_entry(line, m.end(), cue_at(m.start()), base, None, m.group(0), True, shown))
                continue
            entry = _date_entry(line, m.end(), cue_at(m.start()), base, day, m.group(0), True, shown)
            if entry and ranged and day is not None:
                entry["note"] = f"연도가 없어 앞 시작일에 이어지는 {day.year}년으로 봄"
            found.append(entry)
        if "(" in line:
            for m in RE_MD_BARE.finditer(line):  # '12.31(목)까지', '2/10(수)' — 요일이 붙고 그 요일이 맞는 해가 있을 때만
                if not free(*m.span()):
                    continue
                num_end = line.rfind("(", m.start(), m.start(3))
                num_end = len(line[:num_end].rstrip())
                if FRACTION_AFTER.match(line, num_end, num_end + TAIL_WINDOW) or line[:m.start()].rstrip().endswith("의"):
                    continue  # '2/3(수) 이상 찬성', '세액의 1/2'는 분수
                day = _weekday_year(base, int(m.group(1)), int(m.group(2)), m.group(3))
                if day is None:
                    continue
                take(*m.span())
                is_due = bool(BARE_DUE_AFTER.match(line, num_end, num_end + TAIL_WINDOW)
                              or BARE_DUE_BEFORE.search(line[max(0, m.start() - 12):m.start()]))
                found.append(_date_entry(line, num_end, is_due, base, day, line[m.start():num_end], True, shown))
    # 같은 날짜는 한 번만(기한으로 잡힌 것을 남김)
    out: dict[str, dict] = {}
    for d in found:
        if d is None:
            continue
        prev = out.get(d["date"])
        if prev is None or (d["is_deadline"] and not prev["is_deadline"]):
            out[d["date"]] = d
    rel = [{"date": ln, "d_day": None, "is_deadline": True, "line": ln, "year_inferred": False, "relative": True,
            "note": "상대 기한 — 날짜를 계산하지 않음(기준 날짜를 원문에서 확인)"} for ln in relative[:RELATIVE_MAX]]
    return list(out.values()) + rel


def _date_label(d: dict) -> str:
    if d.get("relative"):
        return f"「{d['line']}」 {RELATIVE_TAIL}"
    if d.get("invalid"):
        return f"'{d['date']}' — 없는 날짜(발신 기관에 확인)"
    if d["year_inferred"]:
        if d["d_day"] >= 0:
            return f"{d['date']} (D-{d['d_day']}, 연도가 없어 {d['date'][:4]}년으로 봄)"
        return f"{d['date']} ({-d['d_day']}일 전으로 보임 — 연도 확인)"
    return f"{d['date']} (D-{d['d_day']})" if d["d_day"] >= 0 else f"{d['date']} (지남)"


OTHER_DATES_MAX = 6
MONEY_LINES_MAX = 6
MONEY_ITEMS_MAX = 50  # 반환 목록 상한(카드는 줄 6개까지)


def _card_markdown(base, hard, deadlines, money_lines, docs, contacts, others=()) -> str:
    """AI 비서가 그대로 보여 줄 할 일 카드(결정적)."""
    def or_none(items):
        return items if items else ["못 찾음"]
    lines = [f"**할 일 카드** (기준일 {base.isoformat()})", ""]
    def capped(items, limit, unit):
        return items[:limit] + ([f"외 {len(items) - limit}{unit}"] if len(items) > limit else [])
    lines.append("- 언제까지: " + "; ".join(or_none(capped([_date_label(d) for d in deadlines], CARD_DUE_MAX, "개"))))
    if others:  # 기한 표시는 없지만 문서에 나온 날짜(행사일·시작일 등)
        shown = sorted(others, key=lambda d: d["date"])[:OTHER_DATES_MAX]
        more = f" 외 {len(others) - len(shown)}개" if len(others) > len(shown) else ""
        lines.append("- 다른 날짜(기한 표시 없음): " + "; ".join(
            _date_label(d) + (" 시작" if d.get("role") == "시작일" else "") for d in shown) + more)
    more = f" 외 {len(money_lines) - MONEY_LINES_MAX}줄" if len(money_lines) > MONEY_LINES_MAX else ""
    lines.append("- 얼마(원문 줄 그대로): "
                 + "; ".join(or_none([f"「{ln}」" for ln in money_lines[:MONEY_LINES_MAX]])) + more)
    lines.append("- 무엇을 준비: " + "; ".join(or_none(capped(docs, CARD_DOC_MAX, "줄"))))
    lines.append("- 어디에 묻나: " + "; ".join(or_none(capped(contacts, CARD_CONTACT_MAX, "줄"))))
    if hard:
        lines.append("")
        lines.append("**어려운 말 풀이**")
        for h in hard:
            lines.append(f"- {h['word']}: {h['label']} '{h['easy']}'")
    return "\n".join(lines)


def _hard_words(text: str) -> list[dict]:
    """국립국어원 다듬은 말(사전)과 이 도구 약어표에 있는 말만. 풀이를 모르는 약어·영어 낱말은 싣지 않는다."""
    hard, seen = [], set()
    for f in check_words(text):
        if f.original in seen or _everyday(f.original) or f.original in SENSE_SPLIT:  # 뜻이 갈리는 말은 풀지 않음
            continue
        seen.add(f.original)
        hard.append({"word": f.original, "easy": " ".join(f.suggestion.split()), "where_line": f.line, "source": f.message,
                     "label": "국립국어원 다듬은 말"})
    base_up = {k.upper(): v for k, v in BASE_ACRONYMS.items()}
    for f in check_latin(text):
        up = f.original.upper()
        if up in seen or up not in base_up:
            continue
        seen.add(up)
        hard.append({"word": f.original, "easy": base_up[up], "where_line": f.line,
                     "source": "이 도구 기본 약어표(국립국어원 다듬은 말에 없음)", "label": "이 도구 약어표"})
    return hard


def explain_received_notice(text: str, base_date: str | None = None) -> dict:
    try:
        base = parse_base_date(base_date)
    except ValueError as e:
        return {"error": f"{e}", "todo_card_markdown": f"{e}", "base_date": base_date}
    base_src = "입력값" if base_date and str(base_date).strip() else "오늘(한국 시간) — 시계를 쓰는 유일한 경우"
    if not text or not text.strip():
        return {"todo_card_markdown": EMPTY_MSG, "base_date": base.isoformat(), "base_date_source": base_src,
                "deterministic_note": EMPTY_MSG, "hard_words": [],
                "todo_card": {"deadlines": "못 찾음", "other_dates": [], "amounts": "못 찾음",
                              "documents_to_prepare": "못 찾음", "contacts": "못 찾음"},
                "limits": "텍스트로 붙여 넣은 내용만 읽습니다."}
    if len(text) > MAX_CHARS:
        return {"error": TOO_LONG_MSG, "todo_card_markdown": TOO_LONG_MSG, "base_date": base.isoformat(),
                "base_date_source": base_src}
    hard = _hard_words(text)
    lines = text.split("\n")
    contacts = [_clip(ln, _phones(ln)) for ln in lines if _is_contact(ln)]
    docs = []
    for i, ln in enumerate(lines):
        if not DOC_CUE.search(ln):
            continue
        docs.append(ln.strip()[:80])
        head = ln.strip()
        if len(head) > DOC_LIST_HEAD_MAX and not head.endswith((":", "：")):
            continue  # 문장 속 '지참하시어'는 아래 글머리 목록의 제목이 아님
        seen = 0
        for j in range(i + 1, len(lines)):  # 아래 글머리 목록(빈 줄 빼고 8줄까지)
            nxt = lines[j]
            if not nxt.strip():
                continue
            seen += 1
            if seen > 8:
                break
            if not re.match(r"^\s*([-·ㆍ○□*ㅇ]|\d+[.)]|[가-하][.)]|[①-⑳])", nxt) or DOC_CUE.search(nxt):
                break
            docs.append(nxt.strip()[:80])
    docs = list(dict.fromkeys(docs))
    money = []
    for ln in lines:
        hits = [x.group(0) for x in RE_MONEY.finditer(ln)]
        if hits:
            clipped = _clip(ln, hits)  # 줄마다 한 번만 자름(긴 줄에서 느려지지 않게)
            money.extend({"text": h, "line": clipped} for h in hits)
    money = money[:MONEY_ITEMS_MAX]
    money_lines = list(dict.fromkeys(m["line"] for m in money))
    deadlines = _deadlines(text, base)
    due = [d for d in deadlines if d["is_deadline"]]
    others = [d for d in deadlines if not d["is_deadline"]]
    card = _card_markdown(base, hard, due, money_lines, docs, contacts, others)
    omitted = {k: len(v) - LIST_MAX for k, v in (("deadlines", due), ("other_dates", others),
                                                 ("documents_to_prepare", docs), ("contacts", contacts)) if len(v) > LIST_MAX}
    scam = bool(SCAM_LINK.search(text) and SCAM_WORD.search(text))
    if scam:
        card = "> " + CAUTION + "\n\n" + card
    out = _result(card, base, base_src, hard, due, others, money, docs, contacts)
    if omitted:
        out["todo_card"]["omitted"] = omitted
    if scam:
        out["caution"] = CAUTION
    return out


def _result(card, base, base_src, hard, due, others, money, docs, contacts) -> dict:
    return {
        "todo_card_markdown": card,
        "base_date": base.isoformat(),
        "base_date_source": base_src,
        "deterministic_note": "아래 '어려운 말 풀이'와 '할 일 카드'는 규칙으로 뽑은 결과라 같은 문서·같은 기준일이면 늘 같습니다. "
                              "요약 문장은 이 결과만 바탕으로 쓰고, 여기에 없는 날짜·금액·자격 판단은 지어내지 마세요. "
                              "'어려운 말 풀이'는 낱말 뜻 안내이니 원문 문장에 다듬은 말을 끼워 넣어 다시 쓰지 마세요. "
                              "'연도가 없어 …년으로 봄'·'연도 확인'·'없는 날짜'가 붙은 날짜는 그 단서를 빼지 말고 함께 전하세요. "
                              "'얼마'는 원문 줄을 그대로 옮긴 것이니 금액만 떼어 단정하지 마세요(예: 본인부담금 없음).",
        "hard_words": hard[:LIST_MAX],
        "todo_card": {
            "deadlines": due[:LIST_MAX] or "못 찾음",
            "other_dates": others[:LIST_MAX],
            "amounts": money or "못 찾음",
            "documents_to_prepare": docs[:LIST_MAX] or "못 찾음",
            "contacts": contacts[:LIST_MAX] or "못 찾음",
        },
        "limits": "텍스트로 붙여 넣은 내용만 읽습니다(사진·PDF 직접 읽기 X). 법률 해석·자격 판정은 하지 않고 문의처를 안내합니다.",
    }
