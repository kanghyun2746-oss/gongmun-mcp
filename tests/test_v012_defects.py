"""v0.1.2 회귀 시험: 독립 심사 v2(2026-12-10)에서 심사위원 A·B가 재현한 결함을 그대로 고정한다.

원칙: 확신 없는 판단은 '위반'으로 띄우지 않는다. 조용히 틀리는 것(없는 날짜 통과, 지난 기한 오표시,
사전에 없는 항목을 국어원 이름으로 표시)은 0건이어야 한다.
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from gongmun import (  # noqa: E402
    ENGINE_VERSION,
    check_document,
    explain_received_notice,
    explain_rule,
    find_plain_word,
    fix_document,
    format_amount,
)

TAX_NOTICE = """2026년 2기분 자동차세 납부 안내
납세자: 홍길동
납부기한: 2026. 12. 31.(목)까지
납부할 세액: 123,450원 (기한 후 납부 시 가산세 3% 추가)
※ 연납 신청 시 1월 16일부터 1월 31일까지 신청하면 세액의 5% 공제
납부 방법: 위택스, 가상계좌, ARS(1588-0000)
※ 체납 시 차량 번호판 영치 및 압류 처분될 수 있습니다.
문의: ○○구청 세무1과 02-123-4567"""

ENG_NOTICE = """Notice: Please submit the application by December 31, 2026.
1. 신청 기한: 2026. 12. 31.까지 (Deadline: Dec. 31)
2. Fee: USD 50 / 수수료 50,000원
3. Contact: help@agency.go.kr, Tel 02-123-4567"""


def by_rule(result, rule_id):
    return [f for f in result["findings"] if f["rule_id"] == rule_id]


def displays(result):
    return {(f["rule_id"], f["original"]): f["display"] for f in result["findings"]}


def test_engine_version_is_012():
    assert ENGINE_VERSION == "0.1.2"


# ---------------------------------------------------------------- a. 연도 추정
def test_yearless_dates_after_december_base_are_next_year_not_past():
    r = explain_received_notice(TAX_NOTICE, "2026-12-10")
    card = r["todo_card_markdown"]
    assert "(지남)" not in card
    dates = {d["date"] for d in r["todo_card"]["deadlines"]}
    assert "2027-01-31" in dates and "2026-01-31" not in dates
    assert "2026-12-31" in dates
    inferred = [d for d in r["todo_card"]["deadlines"] if d["date"] == "2027-01-31"][0]
    assert inferred["year_inferred"] is True


def test_range_start_is_not_a_deadline():
    r = explain_received_notice(TAX_NOTICE, "2026-12-10")
    dl = {d["date"] for d in r["todo_card"]["deadlines"]}
    assert "2027-01-16" not in dl  # '1월 16일부터'는 시작일
    assert "2027-01-16" in {d["date"] for d in r["todo_card"]["other_dates"]}


def test_yearless_recent_past_stays_this_year_and_is_hedged():
    r = explain_received_notice("서류는 12월 10일까지 제출해 주세요.", "2026-12-15")
    d = r["todo_card"]["deadlines"][0]
    assert d["date"] == "2026-12-10" and d["d_day"] == -5
    assert "(지남)" not in r["todo_card_markdown"]  # 연도를 추정한 날짜는 단정하지 않음
    assert "연도 확인" in r["todo_card_markdown"]


def test_yearless_deadline_kept_when_line_has_full_date():
    n = "환급금 3만원을 1월 5일까지 신청하세요. 지난 2025. 1. 1. 기한. 금액 1,000,000원"
    r = explain_received_notice(n, "2026-12-15")
    dates = {d["date"] for d in r["todo_card"]["deadlines"]}
    assert "2027-01-05" in dates


# ---------------------------------------------------------------- b. 사전에 없는 말·영어
def test_notice_never_labels_placeholder_or_unknown_words_as_dictionary():
    for doc in (TAX_NOTICE, ENG_NOTICE):
        r = explain_received_notice(doc, "2026-12-10")
        card = r["todo_card_markdown"]
        assert "(한글 풀이)" not in card
        words = {h["word"] for h in r["hard_words"]}
        assert not words & {"ARS", "Please", "the", "Notice", "USD", "Fee", "Contact"}
        for h in r["hard_words"]:
            assert h["easy"] and "(한글 풀이)" not in h["easy"]


def test_notice_reads_english_deadline():
    r = explain_received_notice("Please submit by December 31, 2026.\n수수료 50,000원", "2026-12-15")
    assert [d["date"] for d in r["todo_card"]["deadlines"]] == ["2026-12-31"]
    r2 = explain_received_notice(ENG_NOTICE, "2026-12-15")
    assert [d["date"] for d in r2["todo_card"]["deadlines"]] == ["2026-12-31"]  # 같은 날짜는 한 번


def test_check_document_does_not_gloss_plain_english_words():
    r = check_document("Please submit the application by December 31.\n  끝.", "공문")
    assert not [f for f in by_rule(r, "LATIN-01") if f["original"] in ("Please", "the", "submit")]


# ---------------------------------------------------------------- c. 없는 날짜·시각
@pytest.mark.parametrize("doc", ["2026. 2. 30.까지 제출  끝.", "2026. 13. 45.까지 제출  끝.", "2026년 2월 30일에 엽니다.  끝."])
def test_impossible_dates_are_flagged_for_check(doc):
    r = check_document(doc, "공문")
    hits = by_rule(r, "DATE-04")
    assert hits and hits[0]["display"] == "확인 필요"
    assert "확인 필요" in r["result_table_markdown"]


def test_impossible_time_is_flagged_for_check():
    r = check_document("오후 25시에 집결합니다.  끝.", "공문")
    hits = by_rule(r, "TIME-02")
    assert hits and hits[0]["display"] == "확인 필요"
    assert not by_rule(r, "TIME-01")


def test_weekday_mismatch_is_flagged_for_check():
    r = check_document("일시: 2026. 12. 15.(수) 14:00  끝.", "공문")
    hits = by_rule(r, "DATE-05")
    assert hits and hits[0]["display"] == "확인 필요" and "화" in hits[0]["message"]
    assert not by_rule(check_document("일시: 2026. 12. 15.(화) 14:00  끝.", "공문"), "DATE-05")


def test_notice_impossible_deadline_is_reported_not_missing():
    r = explain_received_notice("납부 기한: 2026. 2. 30.까지", "2026-12-15")
    card = r["todo_card_markdown"]
    assert "못 찾음" not in card.split("\n")[2]
    assert "없는 날짜" in card


# ---------------------------------------------------------------- d. 입력 검증
@pytest.mark.parametrize("base", ["2026/12/15", "2026.12.15", "2026. 12. 15.", "20261215", "2026-12-15"])
def test_base_date_accepts_common_formats(base):
    r = explain_received_notice("검진 기한: 2026. 12. 31.까지", base)
    assert r["base_date"] == "2026-12-15"
    assert r["todo_card"]["deadlines"][0]["d_day"] == 16


def test_base_date_garbage_gives_friendly_error():
    r = explain_received_notice("검진 기한: 2026. 12. 31.까지", "내일")
    assert "error" in r and "YYYY-MM-DD" in r["error"]


@pytest.mark.parametrize("bad", [-1000, 10**20, 10**16])
def test_format_amount_rejects_out_of_range(bad):
    with pytest.raises(ValueError, match="0 이상"):
        format_amount(bad)


def test_format_amount_edges():
    assert format_amount(0) == "금0원(금영원)"
    assert format_amount(10**16 - 1).startswith("금9,999,999,999,999,999원(")


def test_double_end_mark_fix_does_not_break_document():
    fx = fix_document("붙임 1. 회의 자료 1부.  끝끝.", "공문")
    assert fx["fixed_text"] == "붙임 1. 회의 자료 1부.  끝."
    fx2 = fix_document("내용입니다.끝.", "공문")
    assert fx2["fixed_text"] == "내용입니다.  끝."


@pytest.mark.parametrize("empty", ["", "   \n\t "])
def test_empty_input_is_not_scored_100(empty):
    r = check_document(empty, "공문")
    assert r["scores"]["서식_점수"] is None and r["scores"]["쉬운말_점수"] is None
    assert "문서가 비었습니다" in r["result_table_markdown"]
    assert "문서가 비었습니다" in fix_document(empty)["note"]
    assert "문서가 비었습니다" in explain_received_notice(empty, "2026-12-15")["todo_card_markdown"]


def test_find_plain_word_empty_is_friendly():
    r = find_plain_word("  ")
    assert r["refined"] is None and "낱말" in r["source"]


def test_explain_rule_covers_new_rules():
    for rid in ("DATE-04", "DATE-05", "TIME-02"):
        assert "error" not in explain_rule(rid)


# ---------------------------------------------------------------- e. 긴 문서
def test_long_document_table_is_capped():
    base = "1. 일시: 2026년 12월 15일 오후 2시\n  가. 예산: 500,000원\n  다. 장소: 회의실\n"
    r = check_document(base * 200, "공문")
    table = r["result_table_markdown"]
    rows = [ln for ln in table.splitlines() if ln.startswith("| ") and not ln.startswith("| 줄")]
    assert len(rows) <= 41  # 40행 + '외 N건' 안내 행
    assert "외 " in table and "건" in table
    assert len(table) < 8000


def test_easy_score_does_not_depend_on_repetition():
    one = "시는 디지털 거버넌스 로드맵을 발표했다. " + "주민 의견을 듣고 정책을 차근차근 고쳐 나가겠다고 밝혔다. " * 6
    s1 = check_document(one, "보도자료")["scores"]["쉬운말_점수"]
    s400 = check_document(one * 400, "보도자료")["scores"]["쉬운말_점수"]
    assert 0 < s1 < 100
    assert abs(s1 - s400) <= 1


# ---------------------------------------------------------------- f. 판단 완화
def test_press_release_clock_time_is_reference_not_violation():
    doc = "참여 어르신은 오전 10시부터 오후 4시까지 이용할 수 있다."
    r = check_document(doc, "보도자료")
    assert all(f["display"] == "참고" for f in by_rule(r, "TIME-01"))
    assert "TIME-01" not in r["result_table_markdown"]
    r2 = check_document(doc, "일반")
    assert all(f["display"] == "참고" for f in by_rule(r2, "TIME-01"))


def test_official_doc_clock_time_still_violation():
    r = check_document("2026. 12. 15. 오후 2시에 엽니다.  끝.", "공문")
    assert [f["display"] for f in by_rule(r, "TIME-01")] == ["위반"]


def test_time_range_is_fixed_consistently():
    fx = fix_document("  나. 시간: 매일 9시 30분 ~ 12시  끝.", "공문")
    assert "09:30 ~ 12:00" in fx["fixed_text"]


def test_sub_item_and_table_amounts_are_reference():
    doc = """1. 출장 결과를 보고합니다.
  가. 출장비: 45,000원
    1) 교통비: 30,000원
  | 구분 | 금액 |
  | 식비 | 15,000원 |
붙임  출장 결과 보고서 1부.  끝."""
    d = displays(check_document(doc, "공문"))
    assert d[("AMT-01", "45,000원")] == "위반"
    assert d[("AMT-01", "30,000원")] == "참고"
    assert d[("AMT-01", "15,000원")] == "참고"


def test_amount_inside_parentheses_is_not_nested_by_fix():
    doc = "  다. 안건: 2027년도 사업 선정(총 300,000,000원)\n  끝."
    fx = fix_document(doc, "공문")
    assert "(금삼억원))" not in fx["fixed_text"]
    assert "300,000,000원" in fx["fixed_text"]


def test_amount_followed_by_existing_paren_is_not_double_glossed():
    fx = fix_document("예산: 250,000원(25만원)  끝.", "공문")
    assert ")(" not in fx["fixed_text"]


def test_money_line_shows_context_first():
    t = "본인부담금: 없음(단, 추가 검사 시 15,000원)"
    card = explain_received_notice(t, "2026-12-15")["todo_card_markdown"]
    money_line = [ln for ln in card.splitlines() if ln.startswith("- 얼마")][0]
    assert money_line.index("없음") < money_line.index("15,000원")


def test_special_symbol_sections_restart_numbering():
    doc = "□ 사업 1\n 1) 가\n 2) 나\n□ 사업 2\n 1) 다\n  끝."
    r = check_document(doc, "공문")
    assert not by_rule(r, "ITEM-02")
    assert all(f["display"] == "참고" for f in by_rule(r, "ITEM-01"))


# ---------------------------------------------------------------- 심사위원 B 표본: 틀린 '위반' 0건
def test_judge_b_samples_have_no_false_violations():
    press = """보도자료
□ ○○시는 12월 1일부터 '스마트 경로당' 시범사업을 시작한다고 밝혔다.
 ○ 이번 사업에는 총 5억 원이 투입되며, 키오스크와 AI 스피커가 설치된다.
 - 참여 어르신은 오전 10시부터 오후 4시까지 프로그램을 이용할 수 있다."""
    r = check_document(press, "보도자료")
    assert not [f for f in r["findings"] if f["display"] == "위반"]
    letter = """가정통신문
1. 겨울방학 방과후학교 운영 안내
  가. 기간: 2026. 12. 28.(월) ~ 2027. 1. 22.(금)
  나. 시간: 매일 9시 30분 ~ 12시
  다. 수강료: 과목당 30,000원(교재비 별도)
2. 신청 방법: e알리미 또는 학교 홈페이지에서 12월 18일까지 신청"""
    r2 = check_document(letter, "일반")
    assert not [f for f in r2["findings"] if f["display"] in ("위반", "확인 필요")]


def test_long_document_tool_result_stays_small():
    import json
    base = "1. 일시: 2026년 12월 15일 오후 2시\n  가. 예산: 500,000원\n  다. 장소: 회의실\n"
    r = check_document(base * 300, "공문")
    assert len(r["findings"]) <= 100 and r["findings_omitted"] > 0
    assert len(json.dumps(r, ensure_ascii=False)) < 60000
    fx = fix_document(base * 300, "공문")
    assert len(fx["needs_human_review"]) <= 100 and len(fx["applied"]) <= 100


def test_law_text_is_full_or_marked_excerpt():
    # 본부 법령 원문 대조(2026-12-10) 반영: 제2조①·② 전문, 일부만 옮긴 조문은 '(발췌)' 표시
    assert explain_rule("ITEM-02")["basis"].count("공문서(이하 “문서”라 한다)의 내용을 둘 이상의") == 1
    assert "제7조제4항에 따라 아라비아 숫자로 쓰되" in explain_rule("AMT-01")["basis"]
    assert "(발췌)" in explain_rule("END-01")["basis"]
    assert "편람" in explain_rule("DATE-02")["basis"]


# ---------------------------------------------------------------- 실제 보도자료 60건 손 검수(2026-12-10)에서 나온 오탐 유형
def test_acronym_glued_to_korean_name_is_reference():
    r = check_document("담당 부서 대변인실 디지털‧위기소통TF 책임자", "보도자료")
    assert [f["display"] for f in by_rule(r, "LATIN-01")] == ["참고"]
    r2 = check_document("업계와 민관합동 TF 회의를 열었다.", "보도자료")
    assert [f["display"] for f in by_rule(r2, "LATIN-01")] == ["제안"]


def test_agent_is_sense_split_not_sales_agency():
    r = check_document("대상은 개인정보 AI 에이전트 시제품이다.", "보도자료")
    assert all(f["display"] == "참고" for f in by_rule(r, "WORD-01") if f["original"] == "에이전트")


def test_words_inside_event_or_program_names_are_reference():
    for doc, word in (("제1회 한-미 조선해양 비즈니스 파트너십 위크 개최", "파트너십"),
                      ("한-미 조선협력 포럼 및 K-조선 쇼케이스 둘째 날", "쇼케이스"),
                      ("유학생 대상 글로벌 세이프 캠퍼스 프로그램 운영", "글로벌")):
        r = check_document(doc, "보도자료")
        hits = [f for f in by_rule(r, "WORD-01") if f["original"] == word]
        assert hits and hits[0]["display"] == "참고", doc
    r = check_document("글로벌 보호무역주의 장벽을 극복해 나갈 수 있기를 바란다.", "보도자료")
    assert [f["display"] for f in by_rule(r, "WORD-01") if f["original"] == "글로벌"] == ["제안"]


# ---------------------------------------------------------------- 코드 검토(2026-12-10) 지적 — 먼저 실패하는 시험
def test_ban_inside_word_is_not_half_hour():
    out = fix_document("회의는 오후 3시 반드시 참석  끝.", "공문")["fixed_text"]
    assert "드시" not in out.replace("반드시", "")
    assert "15:30" not in out
    r = check_document("오전 10시 반영 결과를 알린다.", "보도자료")
    assert all("10:30" not in f["suggestion"] for f in r["findings"])
    assert any(f["suggestion"] == "15:30" for f in check_document("오후 3시 반에 모임", "공문")["findings"])


def test_bullet_between_numbered_items_keeps_parent_numbering():
    for mark in ("-", "□", "○"):
        doc = f"1. 가나다\n  {mark} 세부\n2. 다음\n3. 마지막  끝."
        r = check_document(doc, "공문")
        assert not by_rule(r, "ITEM-02"), mark
        assert fix_document(doc, "공문")["fixed_text"] == doc


@pytest.mark.parametrize("t", ["24시 30분", "오후 0시 30분", "25시", "오후 13시"])
def test_impossible_time_with_minutes_is_check(t):
    r = check_document(f"회의 {t}에 시작", "공문")
    assert [f["rule_id"] for f in r["findings"] if f["rule_id"].startswith("TIME")] == ["TIME-02"], t


def test_crlf_input_does_not_double_end():
    doc = "제목  안내\r\n본문입니다.  끝.\r\n"
    assert not by_rule(check_document(doc, "공문"), "END-01")
    assert fix_document(doc, "공문")["fixed_text"].count("끝") == 1


def test_huge_amount_with_korean_parenthetical_does_not_raise():
    r = check_document("12345678901234567원(일원)", "공문")
    assert "findings" in r


def test_amount_regex_does_not_hang_on_long_spaces():
    import time
    t0 = time.time()
    check_document("1,000원(" + " " * 3000 + "x", "공문")
    check_document("오후" + " " * 20000 + "3시", "공문")
    assert time.time() - t0 < 3


def test_single_numeral_syllable_parenthetical_is_not_amount():
    r = check_document("1,000원(일)을 냈다.", "공문")
    assert not by_rule(r, "AMT-02")


def test_reference_number_is_not_a_date():
    card = explain_received_notice("접수번호 2026-12-0345 신청", "2026-12-15")["todo_card_markdown"]
    assert "2026-12-03" not in card
    out = fix_document("접수번호 2026-12-3-5 확인  끝.", "공문")["fixed_text"]
    assert "2026-12-3-5" in out


def test_feb_29_without_year_uses_leap_year():
    card = explain_received_notice("2월 29일까지 신청", "2026-12-15")["todo_card_markdown"]
    assert "없는 날짜" not in card and "2028-02-29" in card


def test_dotted_section_number_is_not_a_deadline():
    card = explain_received_notice("3.5.1항 신청 마감", "2026-12-01")["todo_card_markdown"]
    assert "2027-03-05" not in card


def test_non_string_base_date_gets_friendly_error():
    r = explain_received_notice("x", 20261215)
    assert "error" in r or r["base_date"] == "2026-12-15"


def test_midnight_am_zero_is_valid_time():
    r = check_document("오전 0시부터 시행", "공문")
    assert [f["suggestion"] for f in by_rule(r, "TIME-01")] == ["00:00"]


def test_bullet_then_new_numbering_under_heading_still_restarts():
    doc = "□ 추진 배경\n 1. 가\n 2. 나\n□ 추진 내용\n 1. 다\n 2. 라  끝."
    assert not by_rule(check_document(doc, "공문"), "ITEM-02")
