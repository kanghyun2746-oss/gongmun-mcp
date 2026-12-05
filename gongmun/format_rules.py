"""공문서 서식 규칙(날짜·시각·항목 기호·금액·끝·붙임). 정규식만 쓰므로 같은 입력에는 늘 같은 결과가 나온다."""
from __future__ import annotations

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


def format_amount(n: int) -> str:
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


def _valid_date(m: int, d: int) -> bool:
    return 1 <= m <= 12 and 1 <= d <= 31


# ---------------------------------------------------------------- 날짜
RE_DATE_KOR = re.compile(r"((?:19|20)\d{2})\s*년\s*(\d{1,2})\s*월\s*(\d{1,2})\s*일")
RE_DATE_SEP = re.compile(r"(?<![\d.])((?:19|20)\d{2})\s*([.\-/])\s*(\d{1,2})\s*\2\s*(\d{1,2})(\.?)(?!\d)")
RE_MD_KOR = re.compile(r"(?<![년\d])(?<!년 )(\d{1,2})\s*월\s*(\d{1,2})\s*일")


def check_dates(text: str, starts: list[int]) -> list[Finding]:
    out = []
    for m in RE_DATE_KOR.finditer(text):
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if not _valid_date(mo, d):
            continue
        out.append(Finding("DATE-01", _line_of(starts, m.start()), m.start(), m.end(), m.group(0),
                           _canon_date(y, mo, d), MID, "날짜는 연·월·일 글자 대신 온점으로 씁니다.", True))
    for m in RE_DATE_SEP.finditer(text):
        y, mo, d = int(m.group(1)), int(m.group(3)), int(m.group(4))
        if not _valid_date(mo, d):
            continue
        canon = _canon_date(y, mo, d)
        if m.group(0) == canon:
            continue
        out.append(Finding("DATE-02", _line_of(starts, m.start()), m.start(), m.end(), m.group(0), canon, MID,
                           "날짜는 '2026. 12. 1.'처럼 온점 뒤 한 칸, 월·일 앞에 0 없이, 끝에 온점을 찍습니다.", True))
    for m in RE_MD_KOR.finditer(text):
        mo, d = int(m.group(1)), int(m.group(2))
        if not _valid_date(mo, d):
            continue
        out.append(Finding("DATE-03", _line_of(starts, m.start()), m.start(), m.end(), m.group(0),
                           f"{mo}. {d}.", LOW, "연도 없는 날짜도 온점 표기를 권합니다(문장 속 서술이면 그대로 둘 수 있음).", False))
    return out


# ---------------------------------------------------------------- 시각
RE_TIME = re.compile(
    r"(?<![\d가-힣])(오전|오후)?\s*(\d{1,2})\s*시(?![간행청장설도민군기각점대작험공정세트계])(?:\s*(\d{1,2})\s*분|\s*반)?"
)


def check_times(text: str, starts: list[int]) -> list[Finding]:
    out = []
    for m in RE_TIME.finditer(text):
        ampm, h = m.group(1), int(m.group(2))
        mi = int(m.group(3)) if m.group(3) else (30 if m.group(0).endswith("반") else 0)
        if h > 24 or mi > 59:
            continue
        if ampm == "오후" and h < 12:
            h += 12
        if ampm == "오전" and h == 12:
            h = 0
        sugg = f"{h:02d}:{mi:02d}"
        conf = MID if (ampm or m.group(3)) else LOW
        lead = len(m.group(0)) - len(m.group(0).lstrip())
        out.append(Finding("TIME-01", _line_of(starts, m.start()), m.start() + lead, m.end(), m.group(0).strip(), sugg,
                           conf, "시각은 24시각제 숫자와 쌍점으로 씁니다(예: 14:30).", conf == MID))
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


def check_items(text: str, starts: list[int]) -> list[Finding]:
    out = []
    counters: dict[int, int] = {}
    depth = 0
    for li, line in enumerate(text.split("\n")):
        stripped = line.lstrip()
        offset = starts[li] + (len(line) - len(stripped))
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
            if level > depth + 1:
                want = LEVEL_LABEL[depth + 1]
                out.append(Finding("ITEM-01", li + 1, offset, offset + len(tok), tok, f"{want} 단계부터", HIGH,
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
RE_AMOUNT = re.compile(r"(금\s*)?(\d{1,3}(?:,\d{3})+|\d{4,})\s*원(\s*\(\s*금?\s*([가-힣\s]+?)\s*원?\s*정?\s*\))?")


def check_amounts(text: str, starts: list[int], kind: str) -> list[Finding]:
    out = []
    for m in RE_AMOUNT.finditer(text):
        n = int(m.group(2).replace(",", ""))
        kor = m.group(4)
        line = _line_of(starts, m.start())
        if kor:
            val = korean_to_amount(kor)
            if val is not None and val != n:
                out.append(Finding("AMT-02", line, m.start(), m.end(), m.group(0), format_amount(n), HIGH,
                                   f"숫자 {n:,}원과 한글 '{kor}'(={val:,}원)이 다릅니다.", False))
            continue
        if kind != "공문":
            continue
        out.append(Finding("AMT-01", line, m.start(), m.end(), m.group(0).strip(), format_amount(n), MID,
                           "금액은 숫자 다음 괄호에 한글로 적습니다.", True))
    return out


# ---------------------------------------------------------------- 끝 · 붙임
RE_END = re.compile(r"(\S?)([ \t]*)끝[ \t]*\.?[ \t]*$", re.M)
CLOSING_CUES = re.compile(r"^\s*(수신자|기안자|검토자|협조자|결재|시행\s|접수\s|우\s*\d|전화|전송|/|공개|비공개|부분공개)")


def check_end(text: str, starts: list[int], kind: str) -> list[Finding]:
    if kind != "공문":
        return []
    out = []
    found = False
    for m in RE_END.finditer(text):
        if m.group(1) == "" and m.start() > 0 and text[m.start() - 1] not in "\n":
            continue
        found = True
        if m.group(1) and m.group(2) == "":
            out.append(Finding("END-02", _line_of(starts, m.start()), m.start(), m.end(), m.group(0).strip(),
                               m.group(1) + "  끝.", HIGH, "마지막 글자에서 한 글자 띄우고 “끝”을 씁니다.", True))
    if not found:
        lines = text.split("\n")
        body_last = None
        for i, ln in enumerate(lines):
            if CLOSING_CUES.match(ln):
                break
            if ln.strip():
                body_last = i
        if body_last is not None:
            ln = lines[body_last]
            pos = starts[body_last] + len(ln.rstrip())
            out.append(Finding("END-01", body_last + 1, pos, pos, ln.strip()[-15:], "  끝.", MID,
                               "본문(붙임 포함) 마지막 글자 뒤에 한 칸 띄우고 “끝.”을 붙입니다.", True))
    return out


RE_ATTACH = re.compile(r"^[ \t]*붙[ \t]*임[ \t]*(.*)$", re.M)
RE_QTY = re.compile(r"\d+\s*(부|건|매|장|권|식|점|개|쪽)")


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
    findings += check_times(text, starts)
    findings += check_items(text, starts)
    findings += check_amounts(text, starts, kind)
    findings += check_end(text, starts, kind)
    findings += check_attach(text, starts, kind)
    return findings
