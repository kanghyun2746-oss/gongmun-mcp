"""공문 통역사 체험 화면 — 브라우저(Pyodide) 안에서 엔진을 부르는 얇은 연결 코드.

server.py의 MCP 도구 6개와 이름·인자·기본값·본문이 같은 함수로 gongmun 엔진을 그대로 부른다
(같은지는 build.py가 두 파일의 문법 트리를 비교해 확인한다). 판단 로직은 여기에 없다.

call()이 돌려주는 값
  result : 도구 결과 그대로(손대지 않음)
  hash   : 결과를 키 순서로 정렬한 JSON의 SHA-256(같은 결과면 같은 값)
  view   : 화면 표시를 돕는 부가 정보(도구 결과와 따로 둠, 없으면 None)
"""
from __future__ import annotations

import hashlib
import json
import sys

import gongmun

# server.py와 같은 상수·도움 함수(문서 길이 상한, 금액 안내 문구)
MAX_DOC_CHARS = 100_000  # 한 번에 받는 문서 길이 상한(공문 한 건은 이보다 훨씬 짧다). 넘으면 검사하지 않고 한국어로 안내
TOO_LONG_MSG = f"문서가 너무 깁니다(상한 {MAX_DOC_CHARS:,}자). 문서 한 건씩 나누어 넣어 주세요."
AMOUNT_HELP = "금액은 0 이상 9,999,999,999,999,999 이하의 정수(원 단위)만 바꿀 수 있습니다. 예: 113560"


def _too_long(text: object) -> bool:
    return isinstance(text, str) and len(text) > MAX_DOC_CHARS


# ── MCP 도구 6개: server.py와 같은 이름·인자·기본값·본문 ─────────────────────────
def check_official_document(text: str, kind: str = "공문", strict: bool = False) -> dict:
    if _too_long(text):
        return {"error": TOO_LONG_MSG, "result_table_markdown": TOO_LONG_MSG, "summary": TOO_LONG_MSG}
    return gongmun.check_document(text, kind, strict)


def fix_official_document(text: str, kind: str = "공문") -> dict:
    if _too_long(text):
        return {"error": TOO_LONG_MSG, "fixed_text": "", "applied": [], "needs_human_review": [], "note": TOO_LONG_MSG}
    return gongmun.fix_document(text, kind)


def explain_received_notice(text: str, base_date: str = "") -> dict:
    return gongmun.explain_received_notice(text, base_date or None)


def find_plain_word(word: str) -> dict:
    return gongmun.find_plain_word(word)


def format_amount(amount: int) -> str:
    if isinstance(amount, bool) or not isinstance(amount, int) or not 0 <= amount < 10**16:
        return AMOUNT_HELP  # 너무 큰 수는 그대로 되읊지 않는다(수천 자리 숫자에서 영어 예외가 나던 것)
    try:
        return gongmun.format_amount(amount)
    except (ValueError, TypeError, OverflowError):
        return AMOUNT_HELP


def explain_rule(rule_id: str) -> dict:
    return gongmun.explain_rule(rule_id)


TOOLS = {
    fn.__name__: fn
    for fn in (
        check_official_document,
        fix_official_document,
        explain_received_notice,
        find_plain_word,
        format_amount,
        explain_rule,
    )
}


# ── 결과 지문 ────────────────────────────────────────────────────────────────
def result_hash(result) -> str:
    canonical = json.dumps(result, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


# ── 화면 표시용 부가 정보(도구 결과는 바꾸지 않는다) ──────────────────────────────
def _view_check(args: dict, result: dict) -> dict:
    """'참고' 등급 줄에 붙일 짧은 근거 이름(결과 표에 쓰는 것과 같은 엔진 함수에서 얻음)."""
    short = getattr(getattr(gongmun, "engine", None), "_short_basis", None)
    rule_ids = sorted({f["rule_id"] for f in result.get("findings", [])})
    return {"basis_short": {rid: (short(rid) if short else "") for rid in rule_ids}}


def _exact_segments(text: str, kind: str, result: dict) -> dict | None:
    """엔진의 applied 목록을 검사 결과의 글자 위치와 짝지어 만든 조각. 이어 붙인 것이 fixed_text와
    한 글자도 다르지 않을 때만 돌려준다(목록이 줄어서 왔거나 짝이 안 맞으면 None)."""
    checked = gongmun.check_document(text, kind)
    pool = [f for f in checked["findings"] if f.get("auto_fix")]
    used: set[int] = set()
    spans = []
    for applied in result["applied"]:
        for i, finding in enumerate(pool):
            if i not in used and all(finding.get(k) == v for k, v in applied.items()):
                used.add(i)
                spans.append((finding["start"], finding["end"], finding["suggestion"]))
                break
        else:
            return None
    spans.sort(key=lambda s: (s[0], s[1]))
    original, fixed, pos = [], [], 0
    for start, end, suggestion in spans:
        if start < pos:
            return None
        if start > pos:
            same = text[pos:start]
            original.append([0, same])
            fixed.append([0, same])
        if end > start:
            original.append([1, text[start:end]])
        if suggestion:
            fixed.append([1, suggestion])
        pos = end
    if pos < len(text):
        original.append([0, text[pos:]])
        fixed.append([0, text[pos:]])
    if "".join(piece for _, piece in fixed) != result["fixed_text"]:
        return None
    return {"original": original, "fixed": fixed, "method": "exact"}


def _trim_pair(old: str, new: str, original: list, fixed: list) -> None:
    """두 글의 같은 머리·꼬리는 그대로 두고 가운데 다른 부분만 바뀐 곳으로 표시해 조각 목록에 붙인다."""
    if old == new:
        if old:
            original.append([0, old])
            fixed.append([0, new])
        return
    limit = min(len(old), len(new))
    head = 0
    while head < limit and old[head] == new[head]:
        head += 1
    tail = 0
    while tail < limit - head and old[len(old) - 1 - tail] == new[len(new) - 1 - tail]:
        tail += 1
    for source, target in ((old, original), (new, fixed)):
        middle = source[head:len(source) - tail]
        if head:
            target.append([0, source[:head]])
        if middle:
            target.append([1, middle])
        if tail:
            target.append([0, source[len(source) - tail:]])


def _coarse_segments(text: str, fixed_text: str) -> dict:
    """원문과 고친 문서만 견주어 만든 조각(엔진 내부에 기대지 않음). 줄 수가 같으면 줄마다, 다르면 글 전체에서
    처음 달라진 곳부터 마지막 달라진 곳까지를 바뀐 곳으로 표시한다. 조각을 이어 붙이면 늘 두 글과 같다."""
    original: list = []
    fixed: list = []
    old_lines = text.split("\n")
    new_lines = fixed_text.split("\n")
    if len(old_lines) != len(new_lines):
        _trim_pair(text, fixed_text, original, fixed)
    else:
        last = len(old_lines) - 1
        for i, (old, new) in enumerate(zip(old_lines, new_lines)):
            end = "" if i == last else "\n"
            _trim_pair(old + end, new + end, original, fixed)
    return {"original": original, "fixed": fixed, "method": "coarse"}


def _view_fix(args: dict, result: dict) -> dict | None:
    """원문과 고친 문서에서 바뀐 곳을 나란히 보여 줄 조각 목록: [[0 또는 1, 글], ...] (1 = 바뀐 곳)."""
    text = args["text"]
    fixed_text = result["fixed_text"]
    try:
        exact = _exact_segments(text, args.get("kind", "공문"), result)
    except Exception:
        exact = None
    return exact or _coarse_segments(text, fixed_text)


_VIEWS = {
    "check_official_document": _view_check,
    "fix_official_document": _view_fix,
}


# ── 화면에서 부르는 진입점 ─────────────────────────────────────────────────────
def call(tool: str, args_json: str) -> str:
    """도구 이름과 인자(JSON 문자열)를 받아 {"result", "hash", "view"}를 JSON 문자열로 돌려준다."""
    if tool not in TOOLS:
        raise KeyError(f"알 수 없는 도구: {tool}")
    args = json.loads(args_json)
    result = TOOLS[tool](**args)
    view = None
    maker = _VIEWS.get(tool)
    if maker is not None:
        try:
            view = maker(args, result)
        except Exception:  # 부가 정보는 없어도 결과 표시에 지장이 없다
            view = None
    return json.dumps({"result": result, "hash": result_hash(result), "view": view}, ensure_ascii=False)


def warm_up() -> str:
    """사전을 미리 읽어 두고(첫 실행을 빠르게) 엔진 정보를 돌려준다."""
    probe = gongmun.check_document("", "공문")
    rules = getattr(getattr(gongmun, "rules_registry", None), "RULES", {}) or {}
    categories: dict[str, int] = {}
    for rule in rules.values():
        categories[rule.category] = categories.get(rule.category, 0) + 1
    return json.dumps(
        {
            "engine_version": probe.get("engine_version", getattr(gongmun, "ENGINE_VERSION", "")),
            "dictionary": probe.get("dictionary", {}),
            "rules_by_category": categories,
            "python": sys.version.split()[0],
            "tools": sorted(TOOLS),
        },
        ensure_ascii=False,
    )
