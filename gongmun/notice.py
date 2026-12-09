"""받은 공문·고지서 쉽게 풀기(수신자 쪽 보조 기능). 정규식 추출만 하므로 같은 입력·같은 기준일이면 결과가 같다."""
from __future__ import annotations

import datetime as dt
import re

from .words import ACCEPTED_LOANWORDS, check_latin, check_words

# 받는 사람(국민)에게는 풀이가 오히려 낯선 일상 외래어 묶음(예: '모바일 앱'→'이동통신 앱'). 모든 낱말이
# 일상 외래어면 받는 쪽 풀이에서 뺀다. 보내는 쪽 검사(check_official_document)는 그대로(2026-12-09 빌더 실측 반영).
EVERYDAY_PARTS = ACCEPTED_LOANWORDS | {"앱"}


def _everyday(word: str) -> bool:
    return all(p in EVERYDAY_PARTS for p in word.split())

RE_DATES = [
    re.compile(r"((?:19|20)\d{2})\s*[.\-/년]\s*(\d{1,2})\s*[.\-/월]\s*(\d{1,2})\s*일?\.?"),
]
RE_MD = re.compile(r"(?<![\d.])(\d{1,2})\s*[.월]\s*(\d{1,2})\s*[.일]")
DEADLINE_CUE = re.compile(r"까지|기한|마감|이내|납부|제출|신청")
RE_MONEY = re.compile(r"(\d{1,3}(?:,\d{3})+|\d+)\s*(만\s*)?원")
RE_PHONE = re.compile(r"(?<!\d)(0\d{1,2}-\d{3,4}-\d{4}|1\d{3}-\d{4}|\d{3,4}-\d{4})(?!\d)")
DOC_CUE = re.compile(r"(제출\s*서류|구비\s*서류|준비물|필요\s*서류|지참)")
CONTACT_CUE = re.compile(r"(문의|담당|연락처|☎)")


def _kst_today() -> dt.date:
    return (dt.datetime.utcnow() + dt.timedelta(hours=9)).date()


def _deadlines(text: str, base: dt.date) -> list[dict]:
    found = []
    for line in text.split("\n"):
        cue = DEADLINE_CUE.search(line)
        for pat in RE_DATES:
            for m in pat.finditer(line):
                try:
                    d = dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
                except ValueError:
                    continue
                found.append({"date": d.isoformat(), "d_day": (d - base).days, "is_deadline": bool(cue),
                              "line": line.strip()[:80]})
        if not any(p.search(line) for p in RE_DATES):
            for m in RE_MD.finditer(line):
                try:
                    d = dt.date(base.year, int(m.group(1)), int(m.group(2)))
                except ValueError:
                    continue
                found.append({"date": d.isoformat(), "d_day": (d - base).days, "is_deadline": bool(cue),
                              "line": line.strip()[:80], "note": "연도가 없어 기준일의 연도로 봄"})
    return found


def _card_markdown(base, hard, deadlines, money, docs, contacts) -> str:
    """AI 비서가 그대로 보여 줄 할 일 카드(결정적)."""
    def or_none(items):
        return items if items else ["못 찾음"]
    lines = [f"**할 일 카드** (기준일 {base.isoformat()})", ""]
    lines.append("- 언제까지: " + "; ".join(or_none([f"{d['date']} (D-{d['d_day']})" if d['d_day'] >= 0 else f"{d['date']} (지남)" for d in deadlines])))
    lines.append("- 얼마: " + "; ".join(or_none([m["text"] + " — " + m["line"] for m in money])))
    lines.append("- 무엇을 준비: " + "; ".join(or_none(docs)))
    lines.append("- 어디에 묻나: " + "; ".join(or_none(contacts)))
    if hard:
        lines.append("")
        lines.append("**어려운 말 풀이**")
        for h in hard:
            lines.append(f"- {h['word']}: 국립국어원 다듬은 말 '{h['easy']}'")
    return "\n".join(lines)


def explain_received_notice(text: str, base_date: str | None = None) -> dict:
    base = dt.date.fromisoformat(base_date) if base_date else _kst_today()
    hard = []
    seen = set()
    for f in check_words(text) + check_latin(text):
        if f.original in seen or _everyday(f.original):
            continue
        seen.add(f.original)
        hard.append({"word": f.original, "easy": f.suggestion, "where_line": f.line, "source": f.message})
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
    deadlines = _deadlines(text, base)
    card = _card_markdown(base, hard, [d for d in deadlines if d["is_deadline"]], money, docs, contacts)
    return {
        "todo_card_markdown": card,
        "base_date": base.isoformat(),
        "deterministic_note": "아래 '어려운 말 풀이'와 '할 일 카드'는 규칙으로 뽑은 결과라 같은 문서·같은 기준일이면 늘 같습니다. "
                              "요약 문장은 이 결과만 바탕으로 쓰고, 여기에 없는 날짜·금액·자격 판단은 지어내지 마세요. "
                              "'어려운 말 풀이'는 낱말 뜻 안내이니 원문 문장에 다듬은 말을 끼워 넣어 다시 쓰지 마세요.",
        "hard_words": hard,
        "todo_card": {
            "deadlines": [d for d in deadlines if d["is_deadline"]] or "못 찾음",
            "other_dates": [d for d in deadlines if not d["is_deadline"]],
            "amounts": money or "못 찾음",
            "documents_to_prepare": docs or "못 찾음",
            "contacts": contacts or "못 찾음",
        },
        "limits": "텍스트로 붙여 넣은 내용만 읽습니다(사진·PDF 직접 읽기 X). 법률 해석·자격 판정은 하지 않고 문의처를 안내합니다.",
    }
