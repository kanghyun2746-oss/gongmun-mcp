"""v0.1.4 회귀 시험: 본부 체험 페이지 제작 중 찾은 결함(2026-12-10)과 MCP 반환 크기."""
import json
import os
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
sys.path.insert(0, ROOT)

from gongmun import check_document, explain_received_notice, explain_rule, find_plain_word, fix_document  # noqa: E402

PERF_SCRIPT = r'''
import sys, time, json
sys.path.insert(0, sys.argv[1])
import gongmun as g
N = 20000
cases = {"a@": "a@" * (N // 2), "digits": "1" * N, "dots": "." * N, "parens": "(" * N, "hangul": "가" * N,
         "1.": "1." * (N // 2), "spaces": " " * N, "a.": "a." * (N // 2), "a-": "a-" * (N // 2), "www.": "www." * (N // 4),
         "http": "http://" * (N // 7), "@.": "@." * (N // 2), "a@a.": "a@a." * (N // 4), "2026.": "2026." * (N // 5),
         "1,": "1," * (N // 2), "end": "끝" * N, "nl": "\n" * N, "Aa": "Aa" * (N // 2), "A ": "A " * (N // 2),
         "1 ": "1 " * (N // 2), "0si": "0시" * (N // 2), "(1": "(1" * (N // 2), "geum1": "금1" * (N // 2),
         "1won": "1원" * (N // 2), "ga.": "가. " * (N // 3), "box": "□ 가\n" * (N // 4), "K-": "K-" * (N // 2),
         "1-": "1-" * (N // 2), "x@y": "x@y" * (N // 3), "a b@": "a b@" * (N // 4), "1/": "1/" * (N // 2)}
funcs = {"check": lambda t: g.check_document(t, "공문"), "fix": lambda t: g.fix_document(t, "공문"),
         "notice": lambda t: g.explain_received_notice(t, "2026-12-10"), "word": lambda t: g.find_plain_word(t)}
worst = (0.0, "", "")
for cn, t in cases.items():
    for fn, f in funcs.items():
        s = time.perf_counter(); f(t); e = time.perf_counter() - s
        worst = max(worst, (e, cn, fn))
print(json.dumps(worst))
'''


def test_malicious_20k_inputs_finish_within_a_second():
    out = subprocess.run([sys.executable, "-c", PERF_SCRIPT, ROOT], capture_output=True, text=True, timeout=240)
    assert out.returncode == 0, out.stderr[-500:]
    worst = json.loads(out.stdout.strip().splitlines()[-1])
    assert worst[0] < 1.0, worst


def test_end_word_on_a_middle_line_is_not_end_mark():
    doc = "1. 일시: 2026. 12. 15.\n2. 이것으로 회의 끝\n3. 다음 본문입니다."
    assert "END-01" in [f["rule_id"] for f in check_document(doc, "공문")["findings"]]


def test_date_split_across_lines_is_not_joined():
    doc = "1. 일시: 2026년\n12월 15일\n2. 장소: 본관"
    fixed = fix_document(doc, "공문")["fixed_text"]
    assert fixed.count("\n") == doc.count("\n")
    assert "DATE-01" not in [f["rule_id"] for f in check_document(doc, "공문")["findings"] if "\n" in f["original"]]


@pytest.mark.parametrize("doc", ["프로그램 버전 2026.1.2 배포", "설치 파일 v2026.1.2를 받으세요", "제2026.1.2호 문서"])
def test_version_or_number_is_not_a_date_violation(doc):
    rows = check_document(doc, "공문")["findings"]
    assert not [f for f in rows if f["rule_id"].startswith("DATE") and f["display"] == "위반"]


@pytest.mark.parametrize("word", ["서버", "파일", "포트", "터미널", "다운", "백업"])
def test_false_friend_loanwords_are_not_suggested(word):
    rows = check_document(f"새 {word}를 도입합니다.", "공문")["findings"]
    assert not [f for f in rows if f["rule_id"] == "WORD-01"]


def test_english_sentence_words_are_not_acronym_findings():
    rows = check_document("Please arrive at 9 PM. Our KPI is high.", "일반")["findings"]
    assert not [f for f in rows if f["rule_id"] == "LATIN-01"]


def test_placeholder_gloss_never_appears_anywhere():
    for doc in ["XYZQ 사업을 추진합니다.", "KPI를 높입니다.", "QWE 협의체"]:
        blob = json.dumps([check_document(doc, "공문"), fix_document(doc, "공문"), explain_received_notice(doc, "2026-12-10")],
                          ensure_ascii=False)
        assert "(한글 풀이)" not in blob


def test_unknown_rule_gets_friendly_message():
    r = explain_rule("NOPE-99")
    assert "message" in r and "DATE-01" in r["message"] and "error" in r


def test_empty_word_gets_friendly_message():
    r = find_plain_word("")
    assert "넣어 주세요" in r["source"]


def _s1():
    return open(os.path.join(HERE, "data", "S1_기안문.txt"), encoding="utf-8").read()  # 시나리오 1과 같은 파일


def test_mcp_check_result_is_compact_and_table_first():
    import server
    r = server.check_official_document(_s1())
    assert list(r)[0] == "result_table_markdown"
    for k in ("engine_version", "dictionary", "kind", "chars", "scores", "counts_by_rule", "findings", "scope", "how_to_read"):
        assert k in r
    assert "reference_table_markdown" in r and r["reference_table_markdown"].count("\n| ") >= 3
    assert len(json.dumps(r, ensure_ascii=False)) < 3500


def test_mcp_fix_result_is_compact_and_text_first():
    import server
    r = server.fix_official_document(_s1())
    assert list(r)[0] == "fixed_text"
    assert len(json.dumps(r, ensure_ascii=False)) < 2200
