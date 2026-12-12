"""공문 통역사 MCP 서버(Streamable HTTP). gongmun 엔진을 도구 6개로 노출한다.

실행: .venv/Scripts/python server.py  (기본 0.0.0.0:8000, 경로 /mcp)
빌더 사양(12/4 공개)에 따라 배포 방식만 바꾸고 도구 이름·설명·결과 형식은 유지한다(기획서와 일치).
"""
from __future__ import annotations

import os
import re

from mcp.server.fastmcp import FastMCP

import gongmun

REF_ROWS_MAX = 20
FINDINGS_ROWS_MAX = 40
REASON_MAX = 40
MAX_DOC_CHARS = 100_000  # 한 번에 받는 문서 길이 상한(공문 한 건은 이보다 훨씬 짧다). 넘으면 검사하지 않고 한국어로 안내
TOO_LONG_MSG = f"문서가 너무 깁니다(상한 {MAX_DOC_CHARS:,}자). 문서 한 건씩 나누어 넣어 주세요."
AMOUNT_HELP = "금액은 0 이상 9,999,999,999,999,999 이하의 정수(원 단위)만 바꿀 수 있습니다. 예: 113560"


def _too_long(text: object) -> bool:
    return isinstance(text, str) and len(text) > MAX_DOC_CHARS


def _cell(s: str, n: int = 30) -> str:
    return str(s).replace("|", "/").replace("\n", " ")[:n]


def _reason(msg: str) -> str:
    """'참고'로 둔 까닭: 메시지 끝 괄호 속 설명(없으면 '다만' 뒤, 그것도 없으면 메시지 앞부분)."""
    if "다만" in msg:
        return msg.split("다만", 1)[1].strip()
    inner = re.findall(r"\(([^()]*)\)", msg)
    return inner[-1] if inner else msg


def _compact_check(r: dict) -> dict:
    """빌더 에이전트에 넘길 때 잘리지 않게: 결과 표 → 요약 → 참고 표를 맨 앞에, 긴 설명은 짧게 뒤로. 키 이름은 그대로."""
    table = r["result_table_markdown"]
    rows = r.get("findings", [])
    ref = [x for x in rows if x.get("display") == "참고"]
    ref_lines = ["| 줄 | 규칙 | 원문 | 참고 이유 |", "|---|---|---|---|"]
    ref_lines += [f"| {x['line']} | {x['rule_id']} | {_cell(x['original'])} | {_cell(_reason(x['message']), REASON_MAX)} |"
                  for x in ref[:REF_ROWS_MAX]]
    if len(ref) > REF_ROWS_MAX:
        ref_lines.append(f"| … | 외 {len(ref) - REF_ROWS_MAX}건 | | |")
    out = {
        "result_table_markdown": table,
        "summary": table.strip().splitlines()[-1],
        "reference_table_markdown": "\n".join(ref_lines) if ref else "참고 0건",
        "counts_by_rule": r.get("counts_by_rule", {}),
        "scores": r.get("scores", {}),
        "findings": [{k: x[k] for k in ("line", "display", "rule_id", "original", "suggestion")}
                     for x in rows[:FINDINGS_ROWS_MAX]],
        "engine_version": r["engine_version"], "kind": r["kind"], "chars": r["chars"],
        "scope": "법정 서식(날짜·시각·항목 기호·금액·끝·붙임)과 쉬운 말만 검사(맞춤법·내용은 범위 밖).",
        "how_to_read": "위반=법정 서식 어긋남, 확인 필요=달력·요일이 안 맞아 고치지 않고 알림, 제안=쉬운 말·편람 관행, "
                       "참고=허용될 수 있어 표에서 뺌. 근거 조문은 explain_rule(rule_id).",
        "dictionary": "국립국어원 다듬은 말(2026-12-01 수집)",
    }
    omitted = len(rows) - FINDINGS_ROWS_MAX + r.get("findings_omitted", 0)
    if omitted > 0:
        out["findings_omitted"] = omitted
    return out


def _compact_fix(r: dict) -> dict:
    out = {"fixed_text": r["fixed_text"],
           "applied": [{k: x[k] for k in ("line", "rule_id", "original", "suggestion")} for x in r["applied"]],
           "needs_human_review": [{k: x[k] for k in ("line", "rule_id", "original", "suggestion")}
                                  for x in r["needs_human_review"][:FINDINGS_ROWS_MAX]],
           "note": r["note"], "engine_version": r["engine_version"]}
    for k in ("applied_omitted", "needs_human_review_omitted"):
        if k in r:
            out[k] = r[k]
    return out


mcp = FastMCP(
    "공문 통역사",
    instructions=(
        "공문서·보도자료를 법정 서식 규칙과 국립국어원 '다듬은 말'로 검수하는 도구입니다. "
        "도구의 결과는 규칙으로 계산되어 같은 문서엔 늘 같은 결과가 나옵니다. 답하는 순서를 지키세요: "
        "① check_official_document를 썼으면 result_table_markdown을, fix_official_document를 썼으면 fixed_text를(코드 블록으로), explain_received_notice를 썼으면 todo_card_markdown을 "
        "고치거나 줄이지 말고 맨 먼저 그대로 보여 줍니다(표를 먼저, 설명은 그 뒤에만). "
        "표 안의 근거 조문 번호(①②③④⑤ 같은 항 번호 포함)·원문·고친 표현은 한 글자도 바꾸지 말고 도구 결과의 값을 그대로 복사해 인용합니다. "
        "설명에서 조문이나 고친 문장을 다시 말할 때도 도구 결과의 값을 그대로 옮기고, 기억으로 다시 쓰지 않습니다. "
        "고친 문서가 필요하면 직접 옮겨 적지 말고 fix_official_document의 fixed_text(고친 문서 전문)를 그대로 보여 줍니다. "
        "② 그다음 꼭 필요한 설명만 짧게 덧붙입니다. "
        "③ needs_human_review에 남은 항목(금액 불일치·단계 건너뜀·쉬운 말 등)은 사용자가 따로 요청하기 전에는 직접 고쳐 넣지 말고 목록으로만 보여 줍니다. "
        "④ 도구 결과에 없는 규칙 위반·날짜·금액을 지어내지 않습니다. 문체·내용처럼 도구가 보지 않는 의견은 "
        "'AI 의견(참고)'이라고 따로 표시합니다. "
        "보안 안내: 보도자료·안내문·고지서·가정통신문처럼 공개할(공개된) 문서만 넣도록 안내하고, 비공개·개인정보 문서는 넣지 말라고 알려 주세요. "
        "이 서버는 입력한 문서를 저장하지 않습니다."
    ),
    stateless_http=True,
    host=os.environ.get("HOST", "0.0.0.0"),
    port=int(os.environ.get("PORT", "8000")),
)


@mcp.tool()
def check_official_document(text: str, kind: str = "공문", strict: bool = False) -> dict:
    """공문·보도자료 초안을 검사합니다. 날짜·시각 표기, 항목 기호 순서(1.→가.→1)…), 금액 한글 병기,
    '끝' 표시, 붙임 수량, 한글 풀이 없는 로마자 약어, 국립국어원 다듬은 말 대상 외국어를 찾아
    줄 번호·원문·고칠 말·근거(조문/사전 번호)·확신도와 서식·쉬운 말 점수를 돌려줍니다.
    표시: '위반'(법정 서식에 어긋남) · '확인 필요'(달력에 없는 날짜·시각, 날짜와 안 맞는 요일 — 고치지 않고 알림) ·
    '제안'(쉬운 말) · '참고'(관행상 허용될 수 있어 표에서 뺌). 표는 앞 40건까지만 싣습니다.
    결과의 result_table_markdown을 먼저 그대로 보여 주세요(조문 번호·고친 표현은 한 글자도 바꾸지 말고 그대로 인용).
    kind: '공문'(기안문·시행문, 기본값) | '보도자료' | '일반'.
    strict: True면 AI·IT·SNS처럼 널리 쓰는 약어도 '제안'으로 지적(국어원 평가 기준에 맞춰 엄격하게)."""
    if _too_long(text):
        return {"error": TOO_LONG_MSG, "result_table_markdown": TOO_LONG_MSG, "summary": TOO_LONG_MSG}
    return _compact_check(gongmun.check_document(text, kind, strict))


@mcp.tool()
def fix_official_document(text: str, kind: str = "공문") -> dict:
    """확신도 높은 서식 위반(날짜·시각·항목 순서·금액 한글 병기·'끝')만 자동으로 고친 문서를 돌려주고,
    사람이 확인해야 할 것(쉬운 말 바꾸기, 약어 풀이, 금액 불일치, 붙임 수량 등)은 needs_human_review 목록으로 따로 줍니다.
    fixed_text를 고치지 말고 그대로 보여 주고, needs_human_review 항목은 사용자가 요청하기 전에는 반영하지 마세요."""
    if _too_long(text):
        return {"error": TOO_LONG_MSG, "fixed_text": "", "applied": [], "needs_human_review": [], "note": TOO_LONG_MSG}
    return _compact_fix(gongmun.fix_document(text, kind))


@mcp.tool()
def explain_received_notice(text: str, base_date: str = "") -> dict:
    """국민이 받은 공문·고지서·안내문을 쉽게 풀기 위한 자료를 돌려줍니다: 어려운 말 풀이표(다듬은 말),
    할 일 카드(기한과 D-day, 금액이 든 원문 줄, 준비 서류, 문의처). base_date는 'YYYY-MM-DD'(2026/12/15·2026.12.15·20261215도 됨,
    비우면 오늘 — 한국 시간). 연도 없는 날짜는 기준일에 가장 가까운 해(범위의 끝날은 앞 시작일에 이어지는 해)로 보고 그렇게 밝힙니다.
    결과의 todo_card_markdown을 먼저 그대로 보여 주세요('연도 확인'·'없는 날짜' 같은 단서도 빼지 말고).
    찾지 못한 항목은 '못 찾음'으로 나오며, 요약은 이 결과만 바탕으로 쓰세요."""
    return gongmun.explain_received_notice(text, base_date or None)


@mcp.tool()
def find_plain_word(word: str) -> dict:
    """외국어·어려운 말 하나를 국립국어원 '다듬은 말'에서 찾아 쉬운 우리말과 사전 번호를 돌려줍니다."""
    return gongmun.find_plain_word(word)


@mcp.tool()
def format_amount(amount: int) -> str:
    """금액을 공문서 법정 표기로 바꿉니다. 예: 113560 → 금113,560원(금일십일만삼천오백육십원).
    0 이상 9,999,999,999,999,999(약 1경) 이하 정수만 받습니다."""
    if isinstance(amount, bool) or not isinstance(amount, int) or not 0 <= amount < 10**16:
        return AMOUNT_HELP  # 너무 큰 수는 그대로 되읊지 않는다(수천 자리 숫자에서 영어 예외가 나던 것)
    try:
        return gongmun.format_amount(amount)
    except (ValueError, TypeError, OverflowError):
        return AMOUNT_HELP


@mcp.tool()
def explain_rule(rule_id: str) -> dict:
    """규칙 번호(예: ITEM-02, AMT-01)의 근거 조문(전문 또는 발췌 — 발췌는 표시함)과 국가법령정보센터 주소를 돌려줍니다."""
    return gongmun.explain_rule(rule_id)


if __name__ == "__main__":
    mcp.run(transport="streamable-http")
