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
DEADLINE_CUE = re.compile(r"까지|기한|마감|이내|납부|제출|신청|\b(?:by|until|due|deadline|no later than)\b", re.I)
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


def _has_phone(line: str) -> bool:
    return any(not YEAR_RANGE.match(m.group(0)) for m in RE_PHONE.finditer(line))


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
    cands = [m for m in (RE_FULL.search(line, pos), RE_MD.search(line, pos)) if m]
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
    prev = ""
    for line in text.split("\n"):
        # 이 줄에 단서가 없어도 바로 위 짧은 제목 줄('신청기간')에 있으면 그 기간의 날짜로 본다.
        cue = bool(DEADLINE_CUE.search(line)) or (len(prev) <= HEADING_MAX and bool(DEADLINE_CUE.search(prev)))
        if line.strip():
            prev = line.strip()
        taken: list[tuple[int, int]] = []

        def free(s: int, e: int) -> bool:
            return all(e <= a or s >= b for a, b in taken)

        starts: list[tuple[int, dt.date]] = []  # 이 줄의 범위 시작일(끝 위치, 날짜)

        for m in RE_FULL.finditer(line):
            taken.append(m.span())
            starts = [st for st in starts if st[0] > m.start()]  # 연도 있는 끝날로 닫힌 범위의 시작일은 버림
            if START_AFTER.match(line, m.end()) and (sd := real_date(int(m.group(1)), int(m.group(2)), int(m.group(3)))):
                starts.append((m.end(), sd))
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
            before = [st for st in starts if st[0] <= m.start()]
            prior = [before[-1][1]] if before else []
            if before:
                starts.remove(before[-1])  # 시작일은 바로 다음 날짜(그 범위의 끝날) 하나에만 쓴다
            if day is not None and prior:  # '2026. 6. 15. ~ 12. 31.'의 끝날은 시작일의 해(넘어가면 다음 해)
                day = real_date(prior[-1].year, mo, d) or day
                if day < prior[-1]:
                    day = real_date(prior[-1].year + 1, mo, d) or day
            ranged = bool(prior)
            if day is not None and START_AFTER.match(line, m.end()):
                day = _range_start_before_end(line, m.end(), base, day)
                starts.append((m.end(), day))
            if day is None:
                if "월" in m.group(0):  # '13월 45일'처럼 글자로 쓴 없는 날짜만 알림('1. 2.' 같은 번호는 무시)
                    found.append(_date_entry(line, m.end(), cue, base, None, m.group(0), True))
                continue
            entry = _date_entry(line, m.end(), cue, base, day, m.group(0), True)
            if ranged and day is not None:
                entry["note"] = f"연도가 없어 앞 시작일에 이어지는 {day.year}년으로 봄"
            found.append(entry)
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


OTHER_DATES_MAX = 6
MONEY_LINES_MAX = 6
MONEY_ITEMS_MAX = 50  # 반환 목록 상한(카드는 줄 6개까지)


def _card_markdown(base, hard, deadlines, money_lines, docs, contacts, others=()) -> str:
    """AI 비서가 그대로 보여 줄 할 일 카드(결정적)."""
    def or_none(items):
        return items if items else ["못 찾음"]
    lines = [f"**할 일 카드** (기준일 {base.isoformat()})", ""]
    lines.append("- 언제까지: " + "; ".join(or_none([_date_label(d) for d in deadlines])))
    if others:  # 기한 표시는 없지만 문서에 나온 날짜(행사일·시작일 등)
        shown = sorted(others, key=lambda d: d["date"])[:OTHER_DATES_MAX]
        more = f" 외 {len(others) - len(shown)}개" if len(others) > len(shown) else ""
        lines.append("- 다른 날짜(기한 표시 없음): " + "; ".join(
            _date_label(d) + (" 시작" if d.get("role") == "시작일" else "") for d in shown) + more)
    more = f" 외 {len(money_lines) - MONEY_LINES_MAX}줄" if len(money_lines) > MONEY_LINES_MAX else ""
    lines.append("- 얼마(원문 줄 그대로): "
                 + "; ".join(or_none([f"「{ln}」" for ln in money_lines[:MONEY_LINES_MAX]])) + more)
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
    hard = _hard_words(text)
    lines = text.split("\n")
    contacts = [_clip(ln, [m.group(0) for m in RE_PHONE.finditer(ln) if not YEAR_RANGE.match(m.group(0))])
                for ln in lines if CONTACT_CUE.search(ln) or _has_phone(ln)]
    docs = []
    for i, ln in enumerate(lines):
        if not DOC_CUE.search(ln):
            continue
        docs.append(ln.strip()[:80])
        head = ln.strip()
        if len(head) > DOC_LIST_HEAD_MAX and not head.endswith((":", "：")):
            continue  # 문장 속 '지참하시어'는 아래 글머리 목록의 제목이 아님
        for nxt in [x for x in lines[i + 1:] if x.strip()][:8]:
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
    card = _card_markdown(base, hard, due, money_lines, docs, contacts, [d for d in deadlines if not d["is_deadline"]])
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
