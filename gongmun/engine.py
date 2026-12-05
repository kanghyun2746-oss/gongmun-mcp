"""공문 통역사 검수 엔진: 검사(check_document)·자동 수정(fix_document)·점수. 외부 호출·난수 없음."""
from __future__ import annotations

from .format_rules import HIGH, LOW, MID, Finding, check_format
from .rules_registry import RULES
from .words import check_latin, check_words, dict_meta

ENGINE_VERSION = "0.1.0"
KINDS = ("공문", "보도자료", "일반")
PENALTY = {HIGH: 10, MID: 5, LOW: 1}


def _scores(text: str, findings: list[Finding]) -> dict:
    fmt = [f for f in findings if RULES[f.rule_id].category == "서식"]
    easy = [f for f in findings if RULES[f.rule_id].category == "쉬운말" and f.confidence in (HIGH, MID)]
    fmt_score = max(0, 100 - sum(PENALTY[f.confidence] for f in fmt))
    per_k = len(easy) / max(1.0, len(text) / 1000)
    easy_score = max(0, round(100 - 8 * per_k))
    return {
        "서식_점수": fmt_score,
        "쉬운말_점수": easy_score,
        "설명": "이 도구의 자체 지표입니다(국어원 공식 평가 점수 아님). 서식: 100에서 높음 10·보통 5·낮음 1점씩 뺌. "
                "쉬운 말: 1,000자당 지적 수(높음·보통) × 8점을 뺌.",
    }


def _display(f: Finding) -> str:
    """보여 줄 등급: 서식 규칙의 높음·보통 = 위반, 쉬운 말의 높음·보통 = 제안, 낮음 = 참고."""
    if f.confidence == LOW:
        return "참고"
    return "위반" if RULES[f.rule_id].category == "서식" else "제안"


SHORT_BASIS = {
    "DATE": "행정업무규정 제7조⑤", "TIME": "행정업무규정 제7조⑤", "ITEM": "행정업무규정 시행규칙 제2조①",
    "AMT": "행정업무규정 시행규칙 제2조②", "END": "행정업무규정 시행규칙 제4조⑤", "ATT": "행정업무규정 시행규칙 제4조④",
    "WORD": "국어기본법 제14조①·국어원 다듬은 말", "LATIN": "국어기본법 제14조①",
}


def _short_basis(rule_id: str) -> str:
    return SHORT_BASIS.get(rule_id.split("-")[0], "")


def _table(rows: list[dict], scores: dict) -> str:
    """AI 비서가 그대로 보여 줄 결과 표(결정적). 참고 등급은 개수만 적는다."""
    shown = [r for r in rows if r["display"] != "참고"]
    lines = ["| 줄 | 표시 | 규칙 | 원문 | 고칠 말 | 근거 |", "|---|---|---|---|---|---|"]
    for r in shown:
        basis = _short_basis(r["rule_id"])
        orig = r["original"].replace("|", "/").replace("\n", " ")[:40]
        sugg = r["suggestion"].replace("|", "/").replace("\n", " ")[:40]
        if r["rule_id"] == "END-01":
            orig, sugg = "(본문 끝)", "한 칸 띄우고 '끝.' 붙임"
        lines.append(f"| {r['line']} | {r['display']} | {r['rule_id']} | {orig} | {sugg} | {basis} |")
    ref = len(rows) - len(shown)
    lines.append("")
    lines.append(f"위반 {sum(r['display'] == '위반' for r in rows)}건 · 제안 {sum(r['display'] == '제안' for r in rows)}건 · "
                 f"참고 {ref}건(표에서 생략) · 서식 점수 {scores['서식_점수']} · 쉬운 말 점수 {scores['쉬운말_점수']}")
    return "\n".join(lines)


def check_document(text: str, kind: str = "공문", strict: bool = False) -> dict:
    if kind not in KINDS:
        kind = "일반"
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
        "how_to_read": "confidence 높음·보통은 규칙 위반 가능성이 큰 것, 낮음은 참고. auto_fix=true인 것만 fix_document가 바꿉니다. "
                       "근거 전문은 explain_rule(rule_id)로 볼 수 있습니다.",
    }


def fix_document(text: str, kind: str = "공문") -> dict:
    """auto_fix가 참이고 확신도 높음·보통인 서식 지적만 바꾼다. 쉬운 말 바꾸기는 문맥 판단이 필요해 제안만 한다."""
    result = check_document(text, kind)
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
    return {
        "engine_version": ENGINE_VERSION,
        "fixed_text": new,
        "applied": applied,
        "needs_human_review": review,
        "note": "쉬운 말·로마자 풀이·항목 단계 건너뜀·금액 불일치는 사람이 확인해 고치도록 남겼습니다.",
    }
