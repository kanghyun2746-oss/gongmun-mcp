"""공문서 서식 규칙(날짜·시각·항목 기호·금액·끝·붙임). 정규식만 쓰므로 같은 입력에는 늘 같은 결과가 나온다."""
from __future__ import annotations

import bisect
import datetime as dt
import re
from dataclasses import dataclass, asdict

HIGH, MID, LOW = "높음", "보통", "낮음"


@dataclass(frozen=True)
class Finding:
    rule_id: str
    line: int  # 1부터
    start: int  # 문서 전체 기준 글자 위치
    end: int
    original: str
    suggestion: str
    confidence: str
    message: str
    auto_fix: bool

    def to_dict(self) -> dict:
        return asdict(self)


# ---------------------------------------------------------------- 금액 한글
_DIGITS = "영일이삼사오육칠팔구"
_SMALL = ["", "십", "백", "천"]
_BIG = ["", "만", "억", "조", "경"]


def amount_to_korean(n: int) -> str:
    """113560 -> 일십일만삼천오백육십 (시행규칙 제2조제2항 예시와 같은 방식: 1도 '일'로 적음)."""
    if n == 0:
        return "영"
    groups = []
    while n > 0:
        groups.append(n % 10000)
        n //= 10000
    out = []
    for gi in range(len(groups) - 1, -1, -1):
        g = groups[gi]
        if g == 0:
            continue
        part = ""
        for pos in range(3, -1, -1):
            d = (g // (10**pos)) % 10
            if d:
                part += _DIGITS[d] + _SMALL[pos]
        out.append(part + _BIG[gi])
    return "".join(out)


def korean_to_amount(s: str) -> int | None:
    s = s.replace(" ", "").replace("금", "").replace("원", "").replace("정", "")
    if not s:
        return None
    total, group, num = 0, 0, 0
    small = {"십": 10, "백": 100, "천": 1000}
    big = {"만": 10**4, "억": 10**8, "조": 10**12}
    for ch in s:
        if ch in _DIGITS:
            num = _DIGITS.index(ch)
        elif ch in small:
            group += (num or 1) * small[ch]
            num = 0
        elif ch in big:
            total += ((group + num) or 1) * big[ch]
            group, num = 0, 0
        else:
            return None
    return total + group + num


AMOUNT_MAX = 10**16 - 1  # 9,999조 9,999억 …: 한글 단위(조)로 읽을 수 있는 가장 큰 값


def format_amount(n: int) -> str:
    """금액을 법정 표기로. 0 이상 AMOUNT_MAX 이하 정수만 받는다(음수·초대형 값은 공문 금액이 아님)."""
    if isinstance(n, bool) or not isinstance(n, int):
        if isinstance(n, float) and n.is_integer():
            n = int(n)
        else:
            raise ValueError(f"금액은 0 이상 {AMOUNT_MAX:,} 이하의 정수(원 단위)만 바꿀 수 있습니다: {n!r}")
    if n < 0 or n > AMOUNT_MAX:
        raise ValueError(f"금액은 0 이상 {AMOUNT_MAX:,} 이하의 정수(원 단위)만 바꿀 수 있습니다: {n:,}")
    return f"금{n:,}원(금{amount_to_korean(n)}원)"


# ---------------------------------------------------------------- 유틸
def _line_index(text: str) -> list[int]:
    starts = [0]
    for m in re.finditer("\n", text):
        starts.append(m.end())
    return starts


def _line_of(starts: list[int], pos: int) -> int:
    lo, hi = 0, len(starts) - 1
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if starts[mid] <= pos:
            lo = mid
        else:
            hi = mid - 1
    return lo + 1


def _canon_date(y: int, m: int, d: int) -> str:
    return f"{y}. {m}. {d}."


def real_date(y: int, m: int, d: int) -> dt.date | None:
    """달력에 있는 날짜면 date, 없으면(2. 30., 13. 45.) None."""
    try:
        return dt.date(y, m, d)
    except ValueError:
        return None


WEEKDAYS = "월화수목금토일"
RE_WEEKDAY_AFTER = re.compile(r"[ \t]*\([ \t]*([월화수목금토일])(?:요일)?[ \t]*\)")
CHECK_MSG_DATE = "달력에 없는 날짜입니다. 표기를 고치기 전에 날짜가 맞는지 확인하세요."


def _impossible_date(starts: list[int], m: re.Match) -> Finding:
    return Finding("DATE-04", _line_of(starts, m.start()), m.start(), m.end(), m.group(0).strip(), "날짜 확인", MID,
                   CHECK_MSG_DATE, False)


def _weekday_check(text: str, starts: list[int], end: int, day: dt.date) -> Finding | None:
    """날짜 바로 뒤 '(화)' 같은 요일이 실제 요일과 다르면 확인 필요(어느 쪽이 틀렸는지 몰라 고치지 않음)."""
    w = RE_WEEKDAY_AFTER.match(text, end)
    if not w:
        return None
    real = WEEKDAYS[day.weekday()]
    if w.group(1) == real:
        return None
    return Finding("DATE-05", _line_of(starts, end), end, w.end(), w.group(0).strip(), f"({real}) 또는 날짜 확인", MID,
                   f"{day.year}. {day.month}. {day.day}.은 {real}요일인데 '{w.group(1)}'로 적혀 있습니다. 날짜와 요일 중 무엇이 맞는지 확인하세요.",
                   False)


# ---------------------------------------------------------------- 날짜
RE_DATE_KOR = re.compile(r"((?:19|20)\d{2})[ \t]*년[ \t]*(\d{1,2})[ \t]*월[ \t]*(\d{1,2})[ \t]*일")  # 줄을 넘지 않음
RE_DATE_SEP = re.compile(r"(?<![\d.])((?:19|20)\d{2})[ \t]*([.\-/])[ \t]*(\d{1,2})[ \t]*\2[ \t]*(\d{1,2})(\.?)(?!\d)(?![.\-/](?!(?:19|20)\d{2}[ \t]*[.\-/])\d)")
RE_MD_KOR = re.compile(r"(?<![년\d])(?<!년 )(\d{1,2})[ \t]*월[ \t]*(\d{1,2})[ \t]*일")


RE_VERSION_BEFORE = re.compile(r"(?:버전|판|번호|제|(?<![A-Za-z])(?:[Vv]er|VER|[Vv]|No|NO)\.?)[ \t]*$|[A-Za-z]$")
RE_DATE_STYLE_ONLY = re.compile(r"\d{4}\.[ \t]*\d{1,2}\.[ \t]*\d{1,2}\.")  # 온점은 맞고 띄어쓰기·0만 다른 표기


def _version_like(text: str, m: re.Match) -> bool:
    """'버전 2026.1.2', 'v2026.1.2', '제2026.1.2호'처럼 날짜가 아니라 버전·번호로 보이는 숫자."""
    before = text[max(0, m.start() - 6):m.start()]
    return bool(RE_VERSION_BEFORE.search(before)) or text[m.end():m.end() + 1] in ("호", "판")


FILE_EXT_LOOKAHEAD = 8  # 날짜 바로 뒤 '.hwpx'까지만 본다
RE_URL_SPAN = re.compile(r"(?:https?://|www\.)[^\s<>\"'“”‘’「」『』]+")
RE_FILE_EXT = re.compile(r"\.(?:hwpx?|pdf|docx?|xlsx?|pptx?|zip|jpe?g|png|gif|txt|csv|odt|mp4|html?)(?![A-Za-z0-9])", re.I)


def _not_a_written_date(text: str, m: re.Match, url_spans: list[tuple[int, int]]) -> bool:
    """누리집 주소·파일 이름·문서 번호 안의 숫자(…/2026.12.11/…, 계획_2026-12-11.hwp, 총무과-2026-12-11)는 날짜 표기로 고치지 않는다."""
    k = bisect.bisect_right(url_spans, (m.start(), len(text) + 1)) - 1
    if k >= 0 and url_spans[k][0] <= m.start() < url_spans[k][1]:
        return True
    before = text[max(0, m.start() - 2):m.start()]
    if before.endswith("_") or text[m.end():m.end() + 1] == "_":
        return True
    if re.search(r"[가-힣A-Za-z]-$", before):
        return True
    right = m.end()
    limit = min(len(text), m.end() + FILE_EXT_LOOKAHEAD)
    while right < limit and not text[right].isspace():
        right += 1
    ext = RE_FILE_EXT.search(text, max(m.start(), m.end() - 1), right)  # 날짜 바로 뒤(같은 덩어리)에 파일 확장자
    return bool(ext)


def is_date_style_only(original: str) -> bool:
    """규정(온점 표기)은 지켰고 띄어쓰기·0 생략만 다른 날짜 — 편람 예시 관행이라 '제안'으로 보여 준다."""
    return bool(RE_DATE_STYLE_ONLY.fullmatch(original.strip()))


def check_dates(text: str, starts: list[int]) -> list[Finding]:
    out = []
    for m in RE_DATE_KOR.finditer(text):
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        day = real_date(y, mo, d)
        if day is None:
            out.append(_impossible_date(starts, m))
            continue
        wk = _weekday_check(text, starts, m.end(), day)
        if wk:
            out.append(wk)
        out.append(Finding("DATE-01", _line_of(starts, m.start()), m.start(), m.end(), m.group(0),
                           _canon_date(y, mo, d), MID, "날짜는 연·월·일 글자 대신 온점으로 씁니다.", True))
    url_spans = [(u.start(), u.end()) for u in RE_URL_SPAN.finditer(text)]
    for m in RE_DATE_SEP.finditer(text):
        if _version_like(text, m) or _not_a_written_date(text, m, url_spans):
            continue
        y, mo, d = int(m.group(1)), int(m.group(3)), int(m.group(4))
        day = real_date(y, mo, d)
        if day is None:
            out.append(_impossible_date(starts, m))
            continue
        end, orig = m.end(), m.group(0)
        if not m.group(5) and text[end:end + 1] == ".":
            end, orig = end + 1, orig + "."  # '2026. 12. 15.-12. 20.'처럼 온점이 이미 있는 날짜: 온점을 겹쳐 찍지 않게 함께 본다
        wk = _weekday_check(text, starts, end, day)
        if wk:
            out.append(wk)
        canon = _canon_date(y, mo, d)
        if orig == canon:
            continue
        msg = ("날짜는 연·월·일 글자 자리에 온점을 찍어 씁니다(마지막 온점 포함)." if not is_date_style_only(orig) else
               "온점 표기는 맞습니다. 온점 뒤 한 칸 띄우고 월·일 앞 0을 빼는 것은 조문이 아니라 행정업무운영 편람 예시를 따른 관행이라 '제안'입니다.")
        out.append(Finding("DATE-02", _line_of(starts, m.start()), m.start(), end, orig, canon, MID, msg, True))
    for m in RE_MD_KOR.finditer(text):
        mo, d = int(m.group(1)), int(m.group(2))
        if real_date(2024, mo, d) is None:  # 윤년 기준: 2월 29일은 있는 날짜
            out.append(_impossible_date(starts, m))
            continue
        out.append(Finding("DATE-03", _line_of(starts, m.start()), m.start(), m.end(), m.group(0),
                           f"{mo}. {d}.", LOW, "연도 없는 날짜도 온점 표기를 권합니다(문장 속 서술이면 그대로 둘 수 있음).", False))
    return out


# ---------------------------------------------------------------- 시각
RE_TIME = re.compile(
    r"(?<![\d가-힣])(오전|오후)?[ \t]{0,3}(\d{1,2})[ \t]{0,2}시(?![간행청장설도민군기각점대작험공정세트계])"
    r"(?:[ \t]{0,2}(\d{1,2})[ \t]{0,2}분|[ \t]{0,2}반(?=$|[^가-힣]|에|까지|부터|쯤|경))?"
)


RE_RANGE_GAP = re.compile(r"[ \t]*(?:[~～∼\-–]|부터|에서)[ \t]*")  # 줄을 넘지 않음
TIME_MSG = "시각은 24시각제 숫자와 쌍점으로 씁니다(예: 14:30)."
TIME_MSG_SOFT = ("시각은 24시각제 숫자와 쌍점으로 씁니다(예: 14:30). 다만 보도자료·안내문처럼 국민이 읽는 글에서는 "
                 "'오전 10시'가 더 쉬운 표기여서 참고로만 알립니다.")
TIME_MSG_AMBIG = ("시각은 24시각제 숫자와 쌍점으로 씁니다(예: 14:30). 오전·오후가 적혀 있지 않아 자동으로 고치지 않았습니다. "
                  "오전인지 오후인지 확인해 고치세요.")
TIME_MSG_DAYPART = ("시각은 24시각제 숫자와 쌍점으로 씁니다(예: 19:30). '저녁·밤'처럼 오전·오후가 아닌 말이 붙어 있어 "
                    "자동으로 고치지 않았습니다. 고칠 말이 맞는지 확인하세요.")
TIME_MSG_RANGE = ("시각은 24시각제 숫자와 쌍점으로 씁니다(예: 14:30). 범위의 앞뒤 시각이 오전인지 오후인지 가릴 수 없어 "
                  "자동으로 고치지 않았습니다.")
RE_DAYPART_BEFORE = re.compile(r"(새벽|아침|낮|점심|저녁|밤|심야|야간)[ \t]{0,3}$")
AMBIG_HOUR_MAX = 8  # 오전·오후 없는 1~8시는 오후(13~20시)일 수 있어 자동으로 고치지 않는다


def _daypart_hour(word: str, h: int) -> int:
    """'저녁 7시' → 19, '밤 12시' → 0처럼 때를 나타내는 말로 24시각을 어림한다(자동 수정에는 쓰지 않고 고칠 말로만 보여 줌)."""
    if word in ("낮", "점심"):
        return h + 12 if 1 <= h <= 5 else h
    if word == "저녁":
        return h + 12 if 5 <= h <= 11 else h
    if word in ("밤", "심야", "야간"):
        if h == 12:
            return 0
        return h + 12 if 6 <= h <= 11 else h
    return 0 if (word == "새벽" and h == 12) else h  # 새벽·아침


def _bare_hour_clear(h: int) -> bool:
    return h == 0 or h > AMBIG_HOUR_MAX


def _with(f: Finding, **kw) -> Finding:
    return Finding(**{**f.to_dict(), **kw})


def check_times(text: str, starts: list[int], kind: str = "공문") -> list[Finding]:
    out: list[Finding] = []
    meta: list[dict | None] = []  # out과 같은 순서: 오전·오후, 때 말, 적힌 시·분, 24시각
    for m in RE_TIME.finditer(text):
        ampm, h = m.group(1), int(m.group(2))
        mi = int(m.group(3)) if m.group(3) else (30 if m.group(0).endswith("반") else 0)
        lead = len(m.group(0)) - len(m.group(0).lstrip())
        # 24시 30분·오후 0시·오후 13시처럼 달력·시계에 없거나 뜻이 갈리는 시각은 고치지 않고 확인 필요로(오전 0시는 00:00).
        if h > 24 or (h == 24 and mi > 0) or mi > 59 or (ampm and h > 12) or (ampm == "오후" and h == 0):
            out.append(Finding("TIME-02", _line_of(starts, m.start()), m.start() + lead, m.end(), m.group(0).strip(),
                               "시각 확인", MID, "있을 수 없는 시각입니다. 표기를 고치기 전에 시각이 맞는지 확인하세요.", False))
            meta.append(None)
            continue
        raw_h = h
        if ampm == "오후" and h < 12:
            h += 12
        if ampm == "오전" and h == 12:
            h = 0
        start = m.start() + lead
        conf = MID if (ampm or m.group(3)) else LOW
        dp = None if ampm else RE_DAYPART_BEFORE.search(text[max(0, start - 8):start])
        if dp and raw_h <= 12:
            # '저녁 7시 30분': 때 말까지 묶어 지적하고 자동으로 고치지 않는다('저녁 07:30'이 되지 않게).
            h = _daypart_hour(dp.group(1), raw_h)
            start -= len(dp.group(0))
            out.append(Finding("TIME-01", _line_of(starts, start), start, m.end(), text[start:m.end()],
                               f"{h:02d}:{mi:02d}", conf, TIME_MSG_DAYPART, False))
            meta.append({"ampm": None, "daypart": True, "raw_h": raw_h, "h": h, "mi": mi})
            continue
        clear = bool(ampm) or _bare_hour_clear(raw_h)
        auto = conf == MID and clear
        msg = TIME_MSG if (auto or conf != MID) else TIME_MSG_AMBIG
        sugg = f"{h:02d}:{mi:02d}"
        if conf == MID and not clear:
            sugg = f"{h:02d}:{mi:02d} 또는 {h + 12:02d}:{mi:02d}"
        out.append(Finding("TIME-01", _line_of(starts, m.start()), start, m.end(), m.group(0).strip(), sugg, conf, msg, auto))
        meta.append({"ampm": ampm, "daypart": False, "raw_h": raw_h, "h": h, "mi": mi})
    # '오후 2시~4시', '9시 30분 ~ 12시'처럼 범위로 이어진 두 시각은 함께 판단한다: 한쪽의 오전·오후를 다른 쪽이 물려받고,
    # 가릴 수 없으면 둘 다 자동으로 고치지 않는다(한쪽만 고쳐 '09:30 ~ 12시', '14:00~04:00'이 되지 않게).
    for i in range(len(out) - 1):
        a, b, ma, mb = out[i], out[i + 1], meta[i], meta[i + 1]
        if not (ma and mb and RE_RANGE_GAP.fullmatch(text[a.end:b.start])):
            continue
        if ma["ampm"] and mb["ampm"]:
            continue
        if ma["daypart"] or mb["daypart"]:
            out[i], out[i + 1] = _range_unclear(a), _range_unclear(b)
            continue
        ta, tb = ma["h"] * 60 + ma["mi"], mb["h"] * 60 + mb["mi"]
        a_known = bool(ma["ampm"]) or _bare_hour_clear(ma["raw_h"])
        b_known = bool(mb["ampm"])
        new_a, new_b = None, None
        if a_known and b_known:
            if tb > ta:
                new_a, new_b = ma["h"], mb["h"]
        elif a_known and not b_known:
            cands = [mb["raw_h"]] + ([mb["raw_h"] + 12] if 1 <= mb["raw_h"] <= 11 else [])
            valid = [c for c in cands if c * 60 + mb["mi"] > ta]
            if valid:  # 시작 시각 뒤에 오는 가장 이른 시각
                new_a, new_b = ma["h"], valid[0]
        elif b_known and not a_known:
            cands = [ma["raw_h"], ma["raw_h"] + 12]
            valid = [c for c in cands if c * 60 + ma["mi"] < tb]
            if len(valid) == 1:  # 둘 다 될 수 있으면(2시~오후 4시) 가리지 않는다
                new_a, new_b = valid[0], mb["h"]
        if new_a is None:
            out[i], out[i + 1] = _range_unclear(a), _range_unclear(b)
            continue
        if {a.confidence, b.confidence} == {LOW}:
            # 둘 다 참고 수준(분 없는 '9시~5시')이면 등급은 그대로 두고 고칠 말만 바로잡는다
            out[i] = _with(a, suggestion=f"{new_a:02d}:{ma['mi']:02d}")
            out[i + 1] = _with(b, suggestion=f"{new_b:02d}:{mb['mi']:02d}")
            continue
        out[i] = _with(a, suggestion=f"{new_a:02d}:{ma['mi']:02d}", confidence=MID, auto_fix=True, message=TIME_MSG)
        out[i + 1] = _with(b, suggestion=f"{new_b:02d}:{mb['mi']:02d}", confidence=MID, auto_fix=True, message=TIME_MSG)
        meta[i] = {**ma, "h": new_a, "ampm": ma["ampm"] or "범위"}
        meta[i + 1] = {**mb, "h": new_b, "ampm": mb["ampm"] or "범위"}
    if kind != "공문":
        # 보도자료·안내문: 법정 표기 대상이긴 하나 국민 대상 글의 관행·쉬운 표기여서 참고로만(심사 v2 실무 지적).
        out = [Finding(**{**f.to_dict(), "confidence": LOW, "auto_fix": False, "message": TIME_MSG_SOFT})
               if f.rule_id == "TIME-01" else f for f in out]
    return out


def _range_unclear(f: Finding) -> Finding:
    """범위의 오전·오후를 가릴 수 없을 때: 지적은 남기되 자동으로 고치지 않는다."""
    if not f.auto_fix:
        return f
    return _with(f, auto_fix=False, message=TIME_MSG_RANGE)


# ---------------------------------------------------------------- 항목 기호
HANGUL_SEQ = "가나다라마바사아자차카타파하"
CIRCLED_NUM = "①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳"
CIRCLED_HAN = "㉮㉯㉰㉱㉲㉳㉴㉵㉶㉷㉸㉹㉺㉻"
LEVEL_PATTERNS = [
    (1, re.compile(r"^(\d{1,2})\.\s+(?=\S)")),
    (2, re.compile(r"^([가-하])\.\s+")),
    (3, re.compile(r"^(\d{1,2})\)\s+")),
    (4, re.compile(r"^([가-하])\)\s+")),
    (5, re.compile(r"^\((\d{1,2})\)\s+")),
    (6, re.compile(r"^\(([가-하])\)\s+")),
    (7, re.compile(rf"^([{CIRCLED_NUM}])\s*")),
    (8, re.compile(rf"^([{CIRCLED_HAN}])\s*")),
]
LEVEL_LABEL = {1: "1.", 2: "가.", 3: "1)", 4: "가)", 5: "(1)", 6: "(가)", 7: "①", 8: "㉮"}


def _marker_index(level: int, tok: str) -> int | None:
    if level in (1, 3, 5):
        return int(tok)
    if level in (2, 4, 6):
        return HANGUL_SEQ.index(tok) + 1 if tok in HANGUL_SEQ else None
    if level == 7:
        return CIRCLED_NUM.index(tok) + 1
    if level == 8:
        return CIRCLED_HAN.index(tok) + 1
    return None


def _marker_text(level: int, idx: int) -> str:
    if level == 7:
        return CIRCLED_NUM[idx - 1] if idx <= len(CIRCLED_NUM) else "?"
    if level == 8:
        return CIRCLED_HAN[idx - 1] if idx <= len(CIRCLED_HAN) else "?"
    if level in (1, 3, 5):
        s = str(idx)
    else:
        s = HANGUL_SEQ[idx - 1] if idx <= len(HANGUL_SEQ) else "?"
    return {1: f"{s}.", 2: f"{s}.", 3: f"{s})", 4: f"{s})", 5: f"({s})", 6: f"({s})"}[level]


RE_SPECIAL_MARK = re.compile(r"^[□■○●◦◎◇◆▶▷►ㆍ·※*\-–]")
RE_LINE_DATE = re.compile(r"^(\d{1,2})\.[ \t]*(\d{1,2})(\.?)[ \t]*(\([ \t]*[월화수목금토일](?:요일)?[ \t]*\))?(?=$|[ \t~～∼\-–(,])(?![ \t]*\d{1,2}\.)")
RE_LINE_DATE_YY = re.compile(r"^([23]\d)\.[ \t]*(\d{1,2})\.[ \t]*(\d{1,2})\.")  # '26. 12. 15.'


def _line_starts_with_date(stripped: str, next_index: int) -> bool:
    """'12. 15.(화) 행사', '12. 15. ~ 12. 17.'처럼 연도 없는 날짜로 시작하는 줄인지. 항목 번호 '12.'와 헷갈리지 않게 한다.
    요일이 붙었으면 날짜로 보고, 요일이 없으면 첫 숫자가 이 단계의 다음 번호와 같을 때만 항목으로 남긴다."""
    m = RE_LINE_DATE_YY.match(stripped)
    if m and int(m.group(1)) != next_index and real_date(2024, int(m.group(2)), int(m.group(3))):
        return True
    m = RE_LINE_DATE.match(stripped)
    if not m or real_date(2024, int(m.group(1)), int(m.group(2))) is None:
        return False
    if m.group(4):
        return True
    return bool(m.group(3)) and int(m.group(1)) != next_index


def check_items(text: str, starts: list[int], kind: str = "공문") -> list[Finding]:
    out = []
    counters: dict[int, int] = {}
    depth = 0
    special_seen = False
    blank_seen = heading_seen = False  # 마지막 번호 항목 뒤로 빈 줄 / 빈 줄 다음의 항목 아닌 줄이 있었는지
    saved: tuple[dict[int, int], int] | None = None
    for li, line in enumerate(text.split("\n")):
        stripped = line.lstrip()
        offset = starts[li] + (len(line) - len(stripped))
        if RE_SPECIAL_MARK.match(stripped):
            # □·○·- 같은 특수 기호(시행규칙 제2조① 단서)로 나눈 단락은 번호를 새로 센다. 다만 '1. … / - 세부 / 2. …'처럼
            # 번호 사이에 낀 글머리표일 수 있으므로 앞 번호 상태를 saved에 두고, 다음 번호가 그 뒤를 잇으면 되살린다.
            if saved is None and counters:
                saved = (dict(counters), depth)
            counters, depth, special_seen = {}, 0, True
            continue
        att = re.match(r"^붙\s*임\s*", stripped)
        if att:
            counters, depth = {}, 0  # 붙임 목록은 번호를 새로 시작
            offset += att.end()
            stripped = stripped[att.end():]
        if _line_starts_with_date(stripped, (counters.get(1, 0) + 1) if depth >= 1 else 1):
            continue  # 날짜로 시작하는 줄(일정표)은 항목이 아님
        if not stripped:
            blank_seen = True
            continue
        for level, pat in LEVEL_PATTERNS:
            m = pat.match(stripped)
            if not m:
                continue
            idx = _marker_index(level, m.group(1))
            if idx is None:
                break
            tok = m.group(0).strip()
            if level in (1, 2) and idx == 1 and counters.get(level, 0) >= 1 and heading_seen and level <= depth:
                # 빈 줄과 제목 줄 뒤에 '1.'(또는 '가.')부터 다시 시작한 둘째 목록은 새 목록으로 본다
                counters, depth, saved = {k: v for k, v in counters.items() if k < level}, level - 1, None
            blank_seen = heading_seen = False
            if saved is not None and level <= saved[1]:
                prev_counters, prev_depth = saved
                if prev_counters.get(level, 0) + 1 == idx:  # 글머리표 앞 번호를 그대로 이음
                    counters = {k: v for k, v in prev_counters.items() if k <= level}
                    depth = level
                saved = None
            if level > depth + 1:
                want = LEVEL_LABEL[depth + 1]
                # 특수 기호 단락 안이거나 공문이 아니면 상위 단계를 생략하는 관행이 있어 참고로만.
                skip_conf = HIGH if (kind == "공문" and not special_seen) else LOW
                out.append(Finding("ITEM-01", li + 1, offset, offset + len(tok), tok, f"{want} 단계부터", skip_conf,
                                   f"'{tok}' 앞에 상위 단계 '{want}' 항목이 없습니다(1.→가.→1)→가)→(1)→(가)→①→㉮).", False))
            expected = 1 if level > depth else counters.get(level, 0) + 1
            if idx != expected:
                want_tok = _marker_text(level, expected)
                out.append(Finding("ITEM-02", li + 1, offset, offset + len(tok), tok, want_tok, HIGH,
                                   f"이 단계의 다음 기호는 '{want_tok}'입니다.", True))
            counters[level] = idx
            for deeper in [k for k in counters if k > level]:
                del counters[deeper]
            depth = level
            break
        else:
            if blank_seen:
                heading_seen = True  # 빈 줄 뒤에 온, 항목이 아닌 줄(제목·설명 문단)
    return out


# ---------------------------------------------------------------- 금액
RE_AMOUNT = re.compile(r"(금[ \t]{0,2})?(?<![\d,])(\d{1,3}(?:,\d{3})+|\d{4,})[ \t]{0,2}원")  # 숫자 덩어리 첫머리에서만 시작
RE_AMOUNT_PAREN = re.compile(r"[ \t]{0,2}\(([^()\n]{1,40})\)")
KOR_UNIT = re.compile(r"[십백천만억조]")


def _amounts(text: str):
    """(시작, 끝, 원문, 금액, 괄호 안 한글 또는 None). 괄호 안이 한글 금액(단위 글자 포함)일 때만 괄호까지 한 덩어리로 본다."""
    for m in RE_AMOUNT.finditer(text):
        end, kor = m.end(), None
        p = RE_AMOUNT_PAREN.match(text, end)
        if p:
            core = re.sub(r"^\s*금\s*", "", p.group(1))
            core = re.sub(r"\s*원?\s*정?\s*$", "", core)
            if core and re.fullmatch(r"[가-힣 \t]+", core) and KOR_UNIT.search(core):
                kor, end = core.strip(), p.end()
        yield m.start(), end, text[m.start():end], int(m.group(2).replace(",", "")), kor


RE_SUB_ITEM = re.compile(rf"^\s*(\d{{1,2}}\)|[가-하]\)|\(\d{{1,2}}\)|\([가-하]\)|[{CIRCLED_NUM}{CIRCLED_HAN}])")


def _amount_context(text: str, start: int, end: int) -> str | None:
    """병기를 강제하지 않을 자리면 그 이유를, 아니면 None. 실무 관행: 본문 총액만 병기하고 표·산출 내역은 숫자만 씀."""
    ls = text.rfind("\n", 0, start) + 1
    le = text.find("\n", end)
    line = text[ls: le if le != -1 else len(text)]
    before = text[ls:start]
    if line.lstrip().startswith("|") or "\t" in line.strip():
        return "표 안의 금액"
    if RE_SUB_ITEM.match(line):
        return "하위 항목(산출 내역)의 금액"
    if before.count("(") > before.count(")"):
        return "괄호 안의 금액(괄호가 겹치지 않게 문장을 고쳐 병기하세요)"
    if re.match(r"\s*\(", text[end:end + 3]):
        return "바로 뒤에 다른 괄호가 있는 금액"
    return None


def check_amounts(text: str, starts: list[int], kind: str) -> list[Finding]:
    out = []
    for start, end, whole, n, kor in _amounts(text):
        if n > AMOUNT_MAX:
            continue  # 한글 단위로 읽을 수 없는 값(공문 금액이 아님)
        line = _line_of(starts, start)
        if kor:
            val = korean_to_amount(kor)
            if val is not None and val != n:
                out.append(Finding("AMT-02", line, start, end, whole, format_amount(n), HIGH,
                                   f"숫자 {n:,}원과 한글 '{kor}'(={val:,}원)이 다릅니다.", False))
            continue
        if kind != "공문":
            continue
        why = _amount_context(text, start, end)
        if why:
            out.append(Finding("AMT-01", line, start, end, whole.strip(), format_amount(n), LOW,
                               f"금액은 숫자 다음 괄호에 한글로 적습니다. 다만 {why}은 본문 총액만 병기하는 관행이 있어 참고로만 알립니다.",
                               False))
            continue
        out.append(Finding("AMT-01", line, start, end, whole.strip(), format_amount(n), MID,
                           "금액은 숫자 다음 괄호에 한글로 적습니다.", True))
    return out


# ---------------------------------------------------------------- 끝 · 붙임
RE_END = re.compile(r"(\S?)([ \t]{0,40})((?:끝[ \t]{0,3})+)\.?[ \t\u00a0\u3000]{0,40}(?=\r?$)", re.M)  # 공백 길이를 묶어 긴 공백에서 느려지지 않게
CLOSING_CUES = re.compile(r"^\s*(수신자|기안자|검토자|협조자|결재|시행\s|접수\s|우\s*\d|전화|전송|/|공개|비공개|부분공개)")
RE_END_DUP_BEFORE = re.compile(r"끝[ \t]{0,3}\.[ \t]{0,3}$")  # '끝. 끝.'의 앞쪽 '끝.'
END_DUP_WINDOW = 10
# 발신명의: '○○시장', '행정안전부장관', '△△초등학교장 (직인생략)'처럼 직위·기관 이름만 있는 짧은 줄
RE_SENDER = re.compile(
    r"^[가-힣○◯〇ㅇ△□·ㆍ]{2,30}?(장|장관|교육감|군수|지사|대표|대표이사|총재|위원회)"
    r"(?:[(\[]?(?:직인생략|직인|관인생략|관인|인)[)\]]?)?$"
    r"|^[(\[]?(?:직인생략|직인|관인생략|관인)[)\]]?$")  # 직인 표시만 있는 줄
RE_SEAL_ONLY = re.compile(r"^[(\[]?(?:직인생략|직인|관인생략|관인)[)\]]?$")
SENDER_MAX_LINES = 3
TAIL_MAX_LINES = 12  # 끝 표시 뒤에 올 수 있는 줄(발신명의·수신자·문의처 등)
TAIL_MAX_CHARS = 80
RE_END_MARK_LEAD = re.compile(r"(?:[ \t\u00a0\u3000]{2,}|\.[ \t\u00a0\u3000]?)$")
RE_SENTENCE_END = re.compile(r"다\.\s*$")


def _sender_at(lines: list[str], i: int) -> bool:
    """i번째 줄이 발신명의인지: 직인 표시만 있는 줄이거나, 바로 앞이 빈 줄이고 직위·기관 이름만 있는 줄.
    '장소 시청 대회의장'처럼 띄어 쓴 다른 낱말이 앞에 붙은 줄은 본문이다."""
    line = lines[i].strip()
    joined = re.sub(r"\s+", "", line)
    if RE_SEAL_ONLY.match(joined):
        return True
    toks = line.split()
    if len(toks) > 2 and not all(len(t) == 1 for t in toks):
        return False
    return i > 0 and not lines[i - 1].strip() and bool(RE_SENDER.match(joined))


def _body_last_line(lines: list[str]) -> int | None:
    """본문(붙임 포함)의 마지막 줄 번호 — 수신자·기안자 같은 끝맺음 줄과 그 앞의 발신명의 줄은 뺀다."""
    body_last = None
    for i, ln in enumerate(lines):
        if CLOSING_CUES.match(ln):
            break
        if ln.strip():
            body_last = i
    if body_last is None:
        return None
    # 본문 뒤에 붙은 발신명의('○○시장')는 본문이 아니다: 앞에 본문 줄이 남아 있을 때만 건너뛴다.
    last = body_last
    for _ in range(SENDER_MAX_LINES):
        if not _sender_at(lines, last):
            break
        prev = next((j for j in range(last - 1, -1, -1) if lines[j].strip()), None)
        if prev is None:
            return body_last
        last = prev
    return last


def _end_mark_with_tail(text: str, starts: list[int], lines: list[str], marks: list[re.Match]) -> re.Match | None:
    """온점까지 찍은 '끝.'으로 끝나는 줄이 있고, 그 뒤가 발신명의·수신자·문의처 같은 짧은 줄 몇 개뿐이면 그 '끝.'이 끝 표시다
    (끝맺음 줄의 모양을 다 알 수 없으므로: 6줄 이하, 줄마다 40자 이하, '…다.'로 끝나는 문장이 아닐 것)."""
    for m in reversed(marks):
        if "." not in text[m.end(3):m.end()]:
            continue
        tail = [ln.strip() for ln in lines[_line_of(starts, m.start()):] if ln.strip()][:TAIL_MAX_LINES + 1]
        if tail:
            # 마지막 줄이 아닌 줄의 '끝.'은 끝 표시답게 적힌 것만 인정한다: 앞이 공백 2칸 이상이거나 온점(+공백 0~1칸)이거나
            # 그 줄이 '끝.'뿐일 때. '접수 끝.'·'행사 끝.'처럼 낱말 뒤 한 칸 띄운 것은 문장 속 낱말로 본다.
            before = text[starts[_line_of(starts, m.start()) - 1]:m.start(3)]
            if before.strip() and not RE_END_MARK_LEAD.search(before):
                return None
        if len(tail) <= TAIL_MAX_LINES and all(len(t) <= TAIL_MAX_CHARS and not RE_SENTENCE_END.search(t) for t in tail):
            return m
        return None  # 마지막 '끝.'만 본다
    return None


def check_end(text: str, starts: list[int], kind: str) -> list[Finding]:
    if kind != "공문":
        return []
    out = []
    lines = text.split("\n")
    body_last = _body_last_line(lines)
    # 줄 끝의 '끝' 가운데 앞 글자에 붙어 시작한 것만(앞이 줄 첫머리·공백이 아닌데 낱말 중간에서 시작한 것은 뺀다)
    marks = [m for m in RE_END.finditer(text)
             if not (m.group(1) == "" and m.start() > 0 and not text[m.start() - 1].isspace())]
    mark = _end_mark_with_tail(text, starts, lines, marks)
    if mark is None:
        # 온점 없는 '끝'이나 뒤에 긴 글이 이어지는 경우: 본문 마지막 줄의 것만 끝 표시로 본다(중간 줄의 '회의 끝'은 아님)
        mark = next((m for m in marks if body_last is None or _line_of(starts, m.start()) - 1 == body_last), None)
    if mark is not None:
        m = mark
        line_start = starts[_line_of(starts, m.start()) - 1]
        s0 = m.start(3)
        while s0 > line_start:  # '끝. 끝.'처럼 온점을 찍고 되풀이한 끝(짧은 창만 보아 긴 줄에서도 빠르게)
            lo = max(line_start, s0 - END_DUP_WINDOW)
            d = RE_END_DUP_BEFORE.search(text[lo:s0])
            if not d:
                break
            s0 = lo + d.start()
        if s0 < m.start(3):
            gap = "" if (s0 == line_start or text[s0 - 1].isspace()) else "  "  # 앞 글자에 붙어 있으면 띄어서
            out.append(Finding("END-02", _line_of(starts, m.start()), s0, m.end(), text[s0:m.end()].strip(),
                               gap + "끝.", HIGH, "“끝”이 두 번 적혀 있습니다. 한 번만 씁니다.", True))
        elif m.group(3).count("끝") > 1:
            out.append(Finding("END-02", _line_of(starts, m.start()), m.start(), m.end(), m.group(0).strip(),
                               m.group(1) + "  끝.", HIGH, "“끝”이 두 번 적혀 있습니다. 한 번만 씁니다.", True))
        elif m.group(1) and m.group(2) == "":
            out.append(Finding("END-02", _line_of(starts, m.start()), m.start(), m.end(), m.group(0).strip(),
                               m.group(1) + "  끝.", HIGH, "마지막 글자에서 한 글자 띄우고 “끝”을 씁니다.", True))
    elif body_last is not None:
        ln = lines[body_last]
        pos = starts[body_last] + len(ln.rstrip())
        out.append(Finding("END-01", body_last + 1, pos, pos, ln.strip()[-15:], "  끝.", MID,
                           "본문(붙임 포함) 마지막 글자 뒤에 한 칸 띄우고 “끝.”을 붙입니다.", True))
    return out


RE_ATTACH = re.compile(r"^[ \t]*붙[ \t]*임[ \t]*(.*)$", re.M)
RE_QTY = re.compile(r"(?<!\d)\d+[ \t]*(부|건|매|장|권|식|점|개|쪽)")


def check_attach(text: str, starts: list[int], kind: str) -> list[Finding]:
    if kind != "공문":
        return []
    out = []
    for m in RE_ATTACH.finditer(text):
        body = re.sub(r"[ \t]*끝[ \t]*\.?[ \t]*$", "", m.group(1)).strip()
        if not body:
            continue  # 다음 줄에 목록이 오는 경우는 따로 보지 않음(한계)
        if not RE_QTY.search(body):
            out.append(Finding("ATT-01", _line_of(starts, m.start()), m.start(1), m.start(1) + len(body), body,
                               body.rstrip(" .") + " 1부.", MID, "첨부물의 명칭과 수량(예: 1부)을 함께 적습니다.", False))
    return out


def check_format(text: str, kind: str = "공문") -> list[Finding]:
    starts = _line_index(text)
    findings: list[Finding] = []
    findings += check_dates(text, starts)
    findings += check_times(text, starts, kind)
    findings += check_items(text, starts, kind)
    findings += check_amounts(text, starts, kind)
    findings += check_end(text, starts, kind)
    findings += check_attach(text, starts, kind)
    return findings
