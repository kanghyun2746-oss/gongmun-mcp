"""공문서 서식 규칙(날짜·시각·항목 기호·금액·끝·붙임). 정규식만 쓰므로 같은 입력에는 늘 같은 결과가 나온다."""
from __future__ import annotations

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
RE_DATE_SEP = re.compile(r"(?<![\d.])((?:19|20)\d{2})[ \t]*([.\-/])[ \t]*(\d{1,2})[ \t]*\2[ \t]*(\d{1,2})(\.?)(?!\d)(?![.\-/]\d)")
RE_MD_KOR = re.compile(r"(?<![년\d])(?<!년 )(\d{1,2})[ \t]*월[ \t]*(\d{1,2})[ \t]*일")


RE_VERSION_BEFORE = re.compile(r"(?:버전|판|번호|제|(?<![A-Za-z])(?:[Vv]er|VER|[Vv]|No|NO)\.?)[ \t]*$|[A-Za-z]$")
RE_DATE_STYLE_ONLY = re.compile(r"\d{4}\.[ \t]*\d{1,2}\.[ \t]*\d{1,2}\.")  # 온점은 맞고 띄어쓰기·0만 다른 표기


def _version_like(text: str, m: re.Match) -> bool:
    """'버전 2026.1.2', 'v2026.1.2', '제2026.1.2호'처럼 날짜가 아니라 버전·번호로 보이는 숫자."""
    before = text[max(0, m.start() - 6):m.start()]
    return bool(RE_VERSION_BEFORE.search(before)) or text[m.end():m.end() + 1] in ("호", "판")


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
    for m in RE_DATE_SEP.finditer(text):
        if _version_like(text, m):
            continue
        y, mo, d = int(m.group(1)), int(m.group(3)), int(m.group(4))
        day = real_date(y, mo, d)
        if day is None:
            out.append(_impossible_date(starts, m))
            continue
        wk = _weekday_check(text, starts, m.end(), day)
        if wk:
            out.append(wk)
        canon = _canon_date(y, mo, d)
        if m.group(0) == canon:
            continue
        msg = ("날짜는 연·월·일 글자 자리에 온점을 찍어 씁니다(마지막 온점 포함)." if not is_date_style_only(m.group(0)) else
               "온점 표기는 맞습니다. 온점 뒤 한 칸 띄우고 월·일 앞 0을 빼는 것은 조문이 아니라 행정업무운영 편람 예시를 따른 관행이라 '제안'입니다.")
        out.append(Finding("DATE-02", _line_of(starts, m.start()), m.start(), m.end(), m.group(0), canon, MID, msg, True))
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


RE_RANGE_GAP = re.compile(r"\s*(?:[~～∼\-–]|부터)\s*")
TIME_MSG = "시각은 24시각제 숫자와 쌍점으로 씁니다(예: 14:30)."
TIME_MSG_SOFT = ("시각은 24시각제 숫자와 쌍점으로 씁니다(예: 14:30). 다만 보도자료·안내문처럼 국민이 읽는 글에서는 "
                 "'오전 10시'가 더 쉬운 표기여서 참고로만 알립니다.")


def check_times(text: str, starts: list[int], kind: str = "공문") -> list[Finding]:
    out: list[Finding] = []
    for m in RE_TIME.finditer(text):
        ampm, h = m.group(1), int(m.group(2))
        mi = int(m.group(3)) if m.group(3) else (30 if m.group(0).endswith("반") else 0)
        lead = len(m.group(0)) - len(m.group(0).lstrip())
        # 24시 30분·오후 0시·오후 13시처럼 달력·시계에 없거나 뜻이 갈리는 시각은 고치지 않고 확인 필요로(오전 0시는 00:00).
        if h > 24 or (h == 24 and mi > 0) or mi > 59 or (ampm and h > 12) or (ampm == "오후" and h == 0):
            out.append(Finding("TIME-02", _line_of(starts, m.start()), m.start() + lead, m.end(), m.group(0).strip(),
                               "시각 확인", MID, "있을 수 없는 시각입니다. 표기를 고치기 전에 시각이 맞는지 확인하세요.", False))
            continue
        if ampm == "오후" and h < 12:
            h += 12
        if ampm == "오전" and h == 12:
            h = 0
        sugg = f"{h:02d}:{mi:02d}"
        conf = MID if (ampm or m.group(3)) else LOW
        out.append(Finding("TIME-01", _line_of(starts, m.start()), m.start() + lead, m.end(), m.group(0).strip(), sugg,
                           conf, TIME_MSG, conf == MID))
    # '9시 30분 ~ 12시'처럼 범위로 이어진 두 시각은 같은 확신도로 맞춘다(한쪽만 고쳐 '09:30 ~ 12시'로 섞이지 않게).
    for i in range(len(out) - 1):
        a, b = out[i], out[i + 1]
        if a.rule_id == b.rule_id == "TIME-01" and RE_RANGE_GAP.fullmatch(text[a.end:b.start]) \
                and {a.confidence, b.confidence} == {MID, LOW}:
            out[i] = Finding(**{**a.to_dict(), "confidence": MID, "auto_fix": True})
            out[i + 1] = Finding(**{**b.to_dict(), "confidence": MID, "auto_fix": True})
    if kind != "공문":
        # 보도자료·안내문: 법정 표기 대상이긴 하나 국민 대상 글의 관행·쉬운 표기여서 참고로만(심사 v2 실무 지적).
        out = [Finding(**{**f.to_dict(), "confidence": LOW, "auto_fix": False, "message": TIME_MSG_SOFT})
               if f.rule_id == "TIME-01" else f for f in out]
    return out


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


def check_items(text: str, starts: list[int], kind: str = "공문") -> list[Finding]:
    out = []
    counters: dict[int, int] = {}
    depth = 0
    special_seen = False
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
        for level, pat in LEVEL_PATTERNS:
            m = pat.match(stripped)
            if not m:
                continue
            idx = _marker_index(level, m.group(1))
            if idx is None:
                break
            tok = m.group(0).strip()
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
RE_END = re.compile(r"(\S?)([ \t]{0,40})((?:끝[ \t]{0,3})+)\.?[ \t]{0,40}(?=\r?$)", re.M)  # 공백 길이를 묶어 긴 공백에서 느려지지 않게
CLOSING_CUES = re.compile(r"^\s*(수신자|기안자|검토자|협조자|결재|시행\s|접수\s|우\s*\d|전화|전송|/|공개|비공개|부분공개)")


def check_end(text: str, starts: list[int], kind: str) -> list[Finding]:
    if kind != "공문":
        return []
    out = []
    found = False
    lines = text.split("\n")
    body_last = None  # 본문(붙임 포함)의 마지막 줄 — 수신자·기안자 같은 끝맺음 줄 앞까지
    for i, ln in enumerate(lines):
        if CLOSING_CUES.match(ln):
            break
        if ln.strip():
            body_last = i
    for m in RE_END.finditer(text):
        if m.group(1) == "" and m.start() > 0 and text[m.start() - 1] not in "\n":
            continue
        if body_last is not None and _line_of(starts, m.start()) - 1 != body_last:
            continue  # 중간 줄의 '회의 끝'은 끝 표시가 아님: 본문 마지막 줄만 본다
        found = True
        if m.group(3).count("끝") > 1:
            out.append(Finding("END-02", _line_of(starts, m.start()), m.start(), m.end(), m.group(0).strip(),
                               m.group(1) + "  끝.", HIGH, "“끝”이 두 번 적혀 있습니다. 한 번만 씁니다.", True))
        elif m.group(1) and m.group(2) == "":
            out.append(Finding("END-02", _line_of(starts, m.start()), m.start(), m.end(), m.group(0).strip(),
                               m.group(1) + "  끝.", HIGH, "마지막 글자에서 한 글자 띄우고 “끝”을 씁니다.", True))
    if not found:
        if body_last is not None:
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
