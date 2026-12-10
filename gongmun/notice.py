"""받은 공문·고지서 쉽게 풀기(수신자 쪽 보조 기능). 정규식 추출만 하므로 같은 입력·같은 기준일이면 결과가 같다.

v0.1.2(독립 심사 v2 반영): 연도 없는 날짜는 기준일에 가장 가까운 해로 보고 '연도 추정'을 밝힌다(12월 고지서의
'1월 31일까지'를 지난 날짜로 잘못 알리지 않음). 'OO부터'는 시작일. 달력에 없는 날짜는 '없는 날짜'로 알린다.
영어 날짜(December 31, 2026)도 읽는다. 어려운 말 풀이는 국립국어원 다듬은 말과 이 도구 약어표에 있는 말만 싣는다.
"""
from __future__ import annotations

import datetime as dt
import re

from .format_rules import real_date
from .words import ACCEPTED_LOANWORDS, BASE_ACRONYMS, check_latin, check_words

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
DEADLINE_CUE = re.compile(r"까지|기한|마감|이내|납부|제출|신청|\b(?:by|until|due|deadline|no later than)\b", re.I)
START_AFTER = re.compile(r"\s*(?:\([^)\n]{1,4}\))?\s*(?:부터|~|～|∼|-\s*\d|from\b)", re.I)
RE_MONEY = re.compile(r"(\d{1,3}(?:,\d{3})+|\d+)\s*(만\s*)?원")
RE_PHONE = re.compile(r"(?<!\d)(0\d{1,2}-\d{3,4}-\d{4}|1\d{3}-\d{4}|\d{3,4}-\d{4})(?!\d)")
DOC_CUE = re.compile(r"(제출\s*서류|구비\s*서류|준비물|필요\s*서류|지참)")
CONTACT_CUE = re.compile(r"(문의|담당|연락처|☎)")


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


def _month_no(name: str) -> int:
    key = name.lower()[:3]
    return [m[:3] for m in _MONTHS].index(key) + 1


def _date_entry(line: str, end: int, cue: bool, base: dt.date, day: dt.date | None, raw: str,
                inferred: bool) -> dict:
    is_start = bool(START_AFTER.match(line, end))
    entry = {"date": day.isoformat() if day else raw.strip(), "d_day": (day - base).days if day else None,
             "is_deadline": cue and not is_start, "line": line.strip()[:80], "year_inferred": inferred}
    if day is None:
        entry["invalid"] = True
        entry["note"] = "달력에 없는 날짜(발신 기관에 확인 필요)"
    elif inferred:
        entry["note"] = f"연도가 없어 기준일에 가장 가까운 {day.year}년으로 봄"
    if is_start:
        entry["role"] = "시작일"
    return entry


def _deadlines(text: str, base: dt.date) -> list[dict]:
    found: list[dict] = []
    for line in text.split("\n"):
        cue = bool(DEADLINE_CUE.search(line))
        taken: list[tuple[int, int]] = []

        def free(s: int, e: int) -> bool:
            return all(e <= a or s >= b for a, b in taken)

        for m in RE_FULL.finditer(line):
            taken.append(m.span())
            day = real_date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            found.append(_date_entry(line, m.end(), cue, base, day, m.group(0), False))
        for m in RE_EN_DMY.finditer(line):
            if free(*m.span()):
                taken.append(m.span())
                day = real_date(int(m.group(3)), _month_no(m.group(2)), int(m.group(1)))
                found.append(_date_entry(line, m.end(), cue, base, day, m.group(0), False))
        for m in RE_EN_MDY.finditer(line):
            if not free(*m.span()):
                continue
            taken.append(m.span())
            mo, d = _month_no(m.group(1)), int(m.group(2))
            if m.group(3):
                found.append(_date_entry(line, m.end(), cue, base, real_date(int(m.group(3)), mo, d), m.group(0), False))
            elif (day := _nearest_year(base, mo, d)) is not None:
                found.append(_date_entry(line, m.end(), cue, base, day, m.group(0), True))
        for m in RE_MD.finditer(line):
            if not free(*m.span()):
                continue
            taken.append(m.span())
            mo, d = int(m.group(1)), int(m.group(2))
            day = _nearest_year(base, mo, d)
            if day is None:
                if "월" in m.group(0):  # '13월 45일'처럼 글자로 쓴 없는 날짜만 알림('1. 2.' 같은 번호는 무시)
                    found.append(_date_entry(line, m.end(), cue, base, None, m.group(0), True))
                continue
            found.append(_date_entry(line, m.end(), cue, base, day, m.group(0), True))
    # 같은 날짜는 한 번만(기한으로 잡힌 것을 남김)
    out: dict[str, dict] = {}
    for d in found:
        prev = out.get(d["date"])
        if prev is None or (d["is_deadline"] and not prev["is_deadline"]):
            out[d["date"]] = d
    return list(out.values())


def _date_label(d: dict) -> str:
    if d.get("invalid"):
        return f"'{d['date']}' — 없는 날짜(발신 기관에 확인)"
    if d["year_inferred"]:
        if d["d_day"] >= 0:
            return f"{d['date']} (D-{d['d_day']}, 연도가 없어 {d['date'][:4]}년으로 봄)"
        return f"{d['date']} ({-d['d_day']}일 전으로 보임 — 연도 확인)"
    return f"{d['date']} (D-{d['d_day']})" if d["d_day"] >= 0 else f"{d['date']} (지남)"


def _card_markdown(base, hard, deadlines, money_lines, docs, contacts) -> str:
    """AI 비서가 그대로 보여 줄 할 일 카드(결정적)."""
    def or_none(items):
        return items if items else ["못 찾음"]
    lines = [f"**할 일 카드** (기준일 {base.isoformat()})", ""]
    lines.append("- 언제까지: " + "; ".join(or_none([_date_label(d) for d in deadlines])))
    lines.append("- 얼마(원문 줄 그대로): " + "; ".join(or_none([f"「{ln}」" for ln in money_lines])))
    lines.append("- 무엇을 준비: " + "; ".join(or_none(docs)))
    lines.append("- 어디에 묻나: " + "; ".join(or_none(contacts)))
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
        if f.original in seen or _everyday(f.original):
            continue
        seen.add(f.original)
        hard.append({"word": f.original, "easy": f.suggestion, "where_line": f.line, "source": f.message,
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
    hard = _hard_words(text)
    lines = text.split("\n")
    contacts = [ln.strip()[:80] for ln in lines if CONTACT_CUE.search(ln) or RE_PHONE.search(ln)]
    docs = []
    for i, ln in enumerate(lines):
        if DOC_CUE.search(ln):
            docs.append(ln.strip()[:80])
            for nxt in lines[i + 1:i + 6]:
                if re.match(r"^\s*([-·ㆍ○□*]|\d+[.)]|[가-하][.)]|[①-⑳])", nxt):
                    docs.append(nxt.strip()[:80])
                elif nxt.strip():
                    break
    money = [{"text": m.group(0), "line": ln.strip()[:80]} for ln in lines for m in RE_MONEY.finditer(ln)]
    money_lines = list(dict.fromkeys(m["line"] for m in money))
    deadlines = _deadlines(text, base)
    due = [d for d in deadlines if d["is_deadline"]]
    card = _card_markdown(base, hard, due, money_lines, docs, contacts)
    return {
        "todo_card_markdown": card,
        "base_date": base.isoformat(),
        "base_date_source": base_src,
        "deterministic_note": "아래 '어려운 말 풀이'와 '할 일 카드'는 규칙으로 뽑은 결과라 같은 문서·같은 기준일이면 늘 같습니다. "
                              "요약 문장은 이 결과만 바탕으로 쓰고, 여기에 없는 날짜·금액·자격 판단은 지어내지 마세요. "
                              "'어려운 말 풀이'는 낱말 뜻 안내이니 원문 문장에 다듬은 말을 끼워 넣어 다시 쓰지 마세요. "
                              "'연도가 없어 …년으로 봄'·'연도 확인'·'없는 날짜'가 붙은 날짜는 그 단서를 빼지 말고 함께 전하세요. "
                              "'얼마'는 원문 줄을 그대로 옮긴 것이니 금액만 떼어 단정하지 마세요(예: 본인부담금 없음).",
        "hard_words": hard,
        "todo_card": {
            "deadlines": due or "못 찾음",
            "other_dates": [d for d in deadlines if not d["is_deadline"]],
            "amounts": money or "못 찾음",
            "documents_to_prepare": docs or "못 찾음",
            "contacts": contacts or "못 찾음",
        },
        "limits": "텍스트로 붙여 넣은 내용만 읽습니다(사진·PDF 직접 읽기 X). 법률 해석·자격 판정은 하지 않고 문의처를 안내합니다.",
    }
