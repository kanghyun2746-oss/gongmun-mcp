"""공문 통역사 검수 엔진: 검사(check_document)·자동 수정(fix_document)·점수. 외부 호출·난수 없음."""
from __future__ import annotations

import re

from .format_rules import HIGH, LOW, MID, Finding, check_format, is_date_style_only
from .rules_registry import RULES
from .words import check_latin, check_words, dict_meta

ENGINE_VERSION = "0.1.8"
CHECK_RULES = {"DATE-04", "DATE-05", "TIME-02"}  # 달력에 없는 날짜·시각, 요일 불일치 → '확인 필요'(고치지 않음)
TABLE_MAX_ROWS = 40
FINDINGS_MAX = 100  # 도구 결과가 대화 창을 넘치지 않게(전체 건수는 표 요약 줄과 counts_by_rule에 있음)
EMPTY_MSG = "문서가 비었습니다. 검사할 글을 붙여 넣어 주세요."
KINDS = ("공문", "보도자료", "일반")
PENALTY = {HIGH: 10, MID: 5, LOW: 1}


EASY_WEIGHT = 4  # 100어절당 어려운 말 1번 = 4점
EASY_MIN_EOJEOL = 20


def _occurrences(text: str, f: Finding) -> int:
    """지적된 말이 글 전체에 몇 번 나오는지(점수가 글 길이·반복에 흔들리지 않게 밀도로 셈)."""
    if f.rule_id == "LATIN-01":
        return max(1, len(re.findall(rf"(?<![A-Za-z0-9]){re.escape(f.original)}(?![A-Za-z0-9])", text)))
    return max(1, text.count(f.original))


def _scores(text: str, findings: list[Finding]) -> dict:
    fmt = [f for f in findings if RULES[f.rule_id].category in ("서식", "확인")]
    easy = [f for f in findings if RULES[f.rule_id].category == "쉬운말" and f.confidence in (HIGH, MID)]
    fmt_score = max(0, 100 - sum(PENALTY[f.confidence] for f in fmt))
    eojeol = max(EASY_MIN_EOJEOL, len(text.split()))
    per_100 = sum(_occurrences(text, f) for f in easy) / eojeol * 100
    easy_score = max(0, round(100 - EASY_WEIGHT * per_100))
    hits = sum(_occurrences(text, f) for f in easy)
    return {
        "서식_점수": fmt_score,
        "쉬운말_점수": easy_score,
        "계산": f"서식: 100 − {sum(PENALTY[f.confidence] for f in fmt)}(지적 {len(fmt)}건) = {fmt_score}. "
                f"쉬운 말: 어려운 말 {hits}번 ÷ {eojeol}어절 × 100 = 100어절당 {per_100:.1f}번 → "
                f"100 − {EASY_WEIGHT} × {per_100:.1f} = {easy_score}",
        "설명": "이 도구의 자체 지표입니다(국어원 공식 평가 점수 아님). 서식: 100에서 높음 10·보통 5·낮음 1점씩 뺌(확인 필요 포함). "
                f"쉬운 말: 100어절당 어려운 말(높음·보통, 같은 말이 여러 번 나오면 모두 셈) × {EASY_WEIGHT}점을 뺌"
                f"({EASY_MIN_EOJEOL}어절보다 짧은 글은 {EASY_MIN_EOJEOL}어절로 셈) — 같은 글을 되풀이해도 점수가 같음.",
    }


def _display(f: Finding) -> str:
    """보여 줄 등급: 확인 규칙 = 확인 필요, 서식 규칙의 높음·보통 = 위반, 쉬운 말의 높음·보통 = 제안, 낮음 = 참고."""
    if f.rule_id in CHECK_RULES:
        return "확인 필요"
    if f.confidence == LOW:
        return "참고"
    if f.rule_id == "DATE-02" and is_date_style_only(f.original):
        return "제안"  # 띄어쓰기·0 생략은 조문이 아니라 편람 예시 관행
    return "위반" if RULES[f.rule_id].category == "서식" else "제안"


SHORT_BASIS = {
    "DATE": "행정업무규정 제7조⑤", "TIME": "행정업무규정 제7조⑤", "ITEM": "행정업무규정 시행규칙 제2조①",
    "AMT": "행정업무규정 시행규칙 제2조②", "END": "행정업무규정 시행규칙 제4조⑤", "ATT": "행정업무규정 시행규칙 제4조④",
    "WORD": "국어기본법 제14조①·국어원 다듬은 말", "LATIN": "국어기본법 제14조①",
}


def _short_basis(rule_id: str, original: str = "") -> str:
    if rule_id in CHECK_RULES:
        return "이 도구 확인 규칙(달력)"
    if rule_id == "DATE-02" and is_date_style_only(original):
        return "행정업무운영 편람 예시(관행)"
    return SHORT_BASIS.get(rule_id.split("-")[0], "")


def _table(rows: list[dict], scores: dict) -> str:
    """AI 비서가 그대로 보여 줄 결과 표(결정적). 참고 등급은 개수만 적는다."""
    shown = [r for r in rows if r["display"] != "참고"]
    lines = ["| 줄 | 표시 | 규칙 | 원문 | 고칠 말 | 근거 |", "|---|---|---|---|---|---|"]
    for r in shown[:TABLE_MAX_ROWS]:
        basis = _short_basis(r["rule_id"], r["original"])
        orig = r["original"].replace("|", "/").replace("\n", " ")[:40]
        sugg = r["suggestion"].replace("|", "/").replace("\n", " ")[:40]
        if r["rule_id"] == "END-01":
            orig, sugg = "(본문 끝)", "한 칸 띄우고 '끝.' 붙임"
        lines.append(f"| {r['line']} | {r['display']} | {r['rule_id']} | {orig} | {sugg} | {basis} |")
    if len(shown) > TABLE_MAX_ROWS:
        lines.append(f"| … | 외 {len(shown) - TABLE_MAX_ROWS}건 | | 표는 앞 {TABLE_MAX_ROWS}건만 | 문서를 나눠 검사하세요 | |")
    ref = len(rows) - len(shown)
    check = sum(r["display"] == "확인 필요" for r in rows)
    check_part = f"확인 필요 {check}건 · " if check else ""
    lines.append("")
    lines.append(f"위반 {sum(r['display'] == '위반' for r in rows)}건 · {check_part}제안 {sum(r['display'] == '제안' for r in rows)}건 · "
                 f"참고 {ref}건(표에서 생략) · 서식 점수 {scores['서식_점수']} · 쉬운 말 점수 {scores['쉬운말_점수']}")
    return "\n".join(lines)


def _empty_result(kind: str) -> dict:
    return {
        "engine_version": ENGINE_VERSION,
        "dictionary": {k: dict_meta().get(k) for k in ("source", "collected", "count", "kept")},
        "kind": kind, "chars": 0, "result_table_markdown": EMPTY_MSG,
        "scores": {"서식_점수": None, "쉬운말_점수": None, "설명": "문서가 비어 점수를 매기지 않았습니다."},
        "counts_by_rule": {}, "findings": [], "scope": "", "how_to_read": EMPTY_MSG,
    }


def check_document(text: str, kind: str = "공문", strict: bool = False) -> dict:
    result = _check(text, kind, strict)
    if len(result["findings"]) > FINDINGS_MAX:
        result = {**result, "findings": result["findings"][:FINDINGS_MAX],
                  "findings_omitted": len(result["findings"]) - FINDINGS_MAX}
    return result


def _check(text: str, kind: str = "공문", strict: bool = False) -> dict:
    if kind not in KINDS:
        kind = "일반"
    if not text or not text.strip():
        return _empty_result(kind)
    findings = check_format(text, kind) + check_words(text, strict) + check_latin(text, strict)
    findings.sort(key=lambda f: (f.start, f.rule_id))
    counts = {}
    for f in findings:
        counts[f.rule_id] = counts.get(f.rule_id, 0) + 1
    rows = [
        dict(f.to_dict(), category=RULES[f.rule_id].category, rule_title=RULES[f.rule_id].title,
             basis_short=RULES[f.rule_id].basis[:60] + "…", display=_display(f))
        for f in findings
    ]
    scores = _scores(text, findings)
    return {
        "engine_version": ENGINE_VERSION,
        "dictionary": {k: dict_meta().get(k) for k in ("source", "collected", "count", "kept")},
        "kind": kind,
        "chars": len(text),
        "result_table_markdown": _table(rows, scores),
        "scores": scores,
        "counts_by_rule": counts,
        "findings": rows,
        "scope": "검사 범위: 법정 서식(날짜·시각·항목 기호·금액·끝·붙임)과 쉬운 말(다듬은 말·로마자 약어). "
                 "맞춤법·띄어쓰기·비문·내용 사실관계는 검사하지 않습니다(범위 밖).",
        "how_to_read": "표시 '위반'은 법정 서식에 어긋난 것, '확인 필요'는 달력에 없는 날짜·시각이나 맞지 않는 요일처럼 "
                       "내용이 틀렸을 수 있어 고치지 않고 알리는 것, '제안'은 쉬운 말 바꾸기와 편람 관행(날짜 띄어쓰기·0 생략), '참고'는 관행상 허용될 수 있어 "
                       "표에서 뺀 것입니다. auto_fix=true인 것만 fix_document가 바꿉니다. 근거 조문(전문 또는 발췌)은 explain_rule(rule_id)로 볼 수 있습니다.",
    }


def fix_document(text: str, kind: str = "공문") -> dict:
    """auto_fix가 참이고 확신도 높음·보통인 서식 지적만 바꾼다. 쉬운 말 바꾸기는 문맥 판단이 필요해 제안만 한다."""
    if not text or not text.strip():
        return {"engine_version": ENGINE_VERSION, "fixed_text": text or "", "applied": [], "needs_human_review": [],
                "note": EMPTY_MSG}
    result = _check(text, kind)
    fixes = [f for f in result["findings"] if f["auto_fix"] and f["confidence"] in (HIGH, MID)]
    fixes.sort(key=lambda f: f["start"], reverse=True)
    new = text
    applied = []
    last_start = len(text) + 1
    for f in fixes:
        if f["end"] > last_start:  # 겹치는 지적은 앞의 것만
            continue
        new = new[: f["start"]] + f["suggestion"] + new[f["end"]:]
        applied.append({k: f[k] for k in ("rule_id", "line", "original", "suggestion")})
        last_start = f["start"]
    applied.reverse()
    review = [{k: f[k] for k in ("rule_id", "line", "original", "suggestion", "confidence", "message")}
              for f in result["findings"] if f not in fixes]
    extra = {}
    if len(applied) > FINDINGS_MAX:
        extra["applied_omitted"] = len(applied) - FINDINGS_MAX
    if len(review) > FINDINGS_MAX:
        extra["needs_human_review_omitted"] = len(review) - FINDINGS_MAX
    return {
        "engine_version": ENGINE_VERSION,
        "fixed_text": new,
        "applied": applied[:FINDINGS_MAX],
        "needs_human_review": review[:FINDINGS_MAX],
        **extra,
        "note": "쉬운 말·로마자 풀이·항목 단계 건너뜀·금액 불일치, 그리고 '확인 필요'(달력에 없는 날짜·시각, 맞지 않는 요일)는 "
                "사람이 확인해 고치도록 남겼습니다.",
    }
