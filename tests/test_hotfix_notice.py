"""v0.1.5 핫픽스(독립 심사 3차, 2026-12-12): 받은 공문 할 일 카드.

원칙: 틀린 기한을 말하느니 '못 찾음'이나 원문 줄 그대로가 낫다.
- 지난 사실의 날짜(신청일·발급일·부과일)와 기산일은 기한이 아니다. 생년월일은 카드에 싣지 않는다.
- 상대 기한은 날짜를 계산하지 않고 원문 줄을 싣는다.
- 연도 없는 기한은 60일 넘게 지난 날짜 대신 앞으로 올 날짜로 본다.
- 문의처는 전화번호 꼴만(계좌·전자납부·고시 번호 제외).
"""
import json
import os
import sys
import time

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from gongmun import explain_received_notice  # noqa: E402
from gongmun.notice import CAUTION, MAX_CHARS, RELATIVE_TAIL  # noqa: E402

BASE = "2026-12-11"
NONE = "- 언제까지: 못 찾음"
TIME_LIMIT = 3.0

S3 = """2026년 하반기 국가건강검진 미수검자 안내
귀하께서는 2026년 국가건강검진 대상자이나 아직 수검하지 않으셨습니다.
검진 기한: 2026. 12. 31.까지
본인부담금: 없음(단, 추가 검사 시 15,000원)
지참물: 신분증, 건강검진표
모바일 앱으로 사전 예약하시면 원스톱 접수 창구에서 바로 검진받을 수 있습니다.
문의: ○○보건소 건강증진팀 055-123-4567"""
S3_CARD = ("**할 일 카드** (기준일 2026-12-15)\n\n- 언제까지: 2026-12-31 (D-16)\n"
           "- 얼마(원문 줄 그대로): 「본인부담금: 없음(단, 추가 검사 시 15,000원)」\n"
           "- 무엇을 준비: 지참물: 신분증, 건강검진표\n"
           "- 어디에 묻나: 문의: ○○보건소 건강증진팀 055-123-4567\n\n"
           "**어려운 말 풀이**\n- 원스톱: 국립국어원 다듬은 말 '한자리, 일괄'")
SCAM_SMS = ("[Web발신] 과태료 미납분 127,000원이 있습니다. 12월 12일까지 미납 시 가산금 부과. "
            "확인: http://bit.ly/abc 문의 070-1234-5678")


def run(text, base=BASE):
    return explain_received_notice(text, base)


def card(text, base=BASE):
    return run(text, base)["todo_card_markdown"]


def line_of(text, head, base=BASE):
    hits = [ln for ln in card(text, base).splitlines() if ln.startswith(head)]
    return hits[0] if hits else ""


def when(text, base=BASE):
    return line_of(text, "- 언제까지", base)


def other(text, base=BASE):
    return line_of(text, "- 다른 날짜", base)


# ---------------------------------------------------------------- 0. 바뀌면 안 되는 것(기획서 시나리오 3)
def test_s3_scenario_is_unchanged():
    r = run(S3, "2026-12-15")
    assert r["todo_card_markdown"] == S3_CARD
    assert r["todo_card"] == {
        "deadlines": [{"date": "2026-12-31", "d_day": 16, "is_deadline": True,
                       "line": "검진 기한: 2026. 12. 31.까지", "year_inferred": False}],
        "other_dates": [],
        "amounts": [{"text": "15,000원", "line": "본인부담금: 없음(단, 추가 검사 시 15,000원)"}],
        "documents_to_prepare": ["지참물: 신분증, 건강검진표"],
        "contacts": ["문의: ○○보건소 건강증진팀 055-123-4567"],
    }
    assert sorted(r) == ["base_date", "base_date_source", "deterministic_note", "hard_words", "limits",
                         "todo_card", "todo_card_markdown"]


# ---------------------------------------------------------------- 1. 지난 사실의 날짜는 기한이 아니다
def test_application_and_decision_dates_are_not_deadlines():
    doc = "신청일: 2026. 11. 2.\n결정일: 2026. 12. 1.\n이의신청: 결정을 안 날부터 90일 이내"
    assert when(doc) == f"- 언제까지: 「이의신청: 결정을 안 날부터 90일 이내」 {RELATIVE_TAIL}"
    assert other(doc) == "- 다른 날짜(기한 표시 없음): 2026-11-02 (지남); 2026-12-01 (지남)"


@pytest.mark.parametrize("label", ["신청일", "결정일", "처분일", "발급일", "발행일", "고지일", "작성일", "통지일",
                                   "접수일", "시행일", "부과일", "위반일시", "발급일자"])
def test_past_fact_labels_never_make_a_deadline(label):
    doc = f"과태료 납부 안내\n{label}: 2026. 12. 1.\n기한 내 납부하지 않으면 가산금이 붙습니다."
    assert when(doc) == NONE


def test_fact_label_followed_by_until_is_still_a_deadline():
    assert when("접수일: 2026. 12. 18.(금)까지") == "- 언제까지: 2026-12-18 (D-7)"


def test_tax_bill_with_birth_date_and_levy_date():
    doc = ("자동차세 납부 고지서\n납세자: 홍길동 (생년월일: 1960. 3. 5.)\n부과일: 2026. 12. 1.\n"
           "납부기한: 2026. 12. 31.까지\n납부할 세액: 123,450원")
    r = run(doc, "2026-12-15")
    assert when(doc, "2026-12-15") == "- 언제까지: 2026-12-31 (D-16)"
    assert "1960" not in r["todo_card_markdown"]  # 생년월일은 카드에 싣지 않는다
    assert "1960-03-05" not in json.dumps(r["todo_card"], ensure_ascii=False)


def test_receipt_date_in_parentheses_is_not_a_deadline():
    doc = "제출하신 서류(2026. 11. 20. 접수)를 검토한 결과 보완이 필요하여 2026. 12. 18.까지 제출 바랍니다."
    assert when(doc) == "- 언제까지: 2026-12-18 (D-7)"
    assert other(doc) == "- 다른 날짜(기한 표시 없음): 2026-11-20 (지남)"


def test_anchor_date_of_relative_deadline_is_not_a_deadline():
    doc = "납부기한: 고지서 발급일(2026. 12. 1.)로부터 30일 이내"
    assert when(doc) == f"- 언제까지: 「{doc}」 {RELATIVE_TAIL}"
    assert other(doc) == "- 다른 날짜(기한 표시 없음): 2026-12-01 (지남)"


# ---------------------------------------------------------------- 2. 시작일·시각 범위
@pytest.mark.parametrize("doc", ["교육일시: 2026. 12. 22.(화) 14:00~16:00", "교육일시: 2026. 12. 22.(화) 14시 ~ 16시",
                                 "교육일시: 2026. 12. 22.(화) 오후 2시 ~ 4시", "일시: 2026. 12. 22.(화) 10:00 - 12:00"])
def test_time_range_is_not_a_date_range(doc):
    assert when(doc) == NONE
    assert other(doc) == "- 다른 날짜(기한 표시 없음): 2026-12-22 (D-11)"


def test_range_start_is_not_the_deadline():
    doc = "신청기간: 12. 1.(화) ~ 12. 15.(화)"
    assert "2026-12-15" in when(doc) and "2026-12-01" not in when(doc)
    assert "2026-12-01" in other(doc) and "시작" in other(doc)
    doc2 = "접수기간: 2026. 12. 14.(월) ~ 12. 18.(금)"
    assert "2026-12-18" in when(doc2) and "2026-12-14" not in when(doc2)
    assert "2026-12-14 (D-3) 시작" in other(doc2)


def test_open_ended_range_is_a_start_not_a_deadline():
    doc = "접수: 12. 15.(화) 10:00 ~ 선착순 마감"
    assert when(doc) == NONE
    assert other(doc) == "- 다른 날짜(기한 표시 없음): 2026-12-15 (D-4, 연도가 없어 2026년으로 봄) 시작"


# ---------------------------------------------------------------- 3. 고지서에서 흔한 기한 표기
@pytest.mark.parametrize("label", ["납기일", "납기", "납부기한", "납기 내", "마감일", "마감"])
def test_due_labels_are_read(label):
    assert when(f"{label}: 2026. 12. 28.") == "- 언제까지: 2026-12-28 (D-17)"


@pytest.mark.parametrize("doc,expected", [
    ("납부기한 : 12.31(목)까지", "2026-12-31 (D-20, 연도가 없어 2026년으로 봄)"),
    ("12.20(일)까지", "2026-12-20 (D-9, 연도가 없어 2026년으로 봄)"),
    ("마감: 12/20(일) 18:00", "2026-12-20 (D-9, 연도가 없어 2026년으로 봄)"),
    ("26.12.31.까지", "2026-12-31 (D-20)"),
    ("'26. 12. 31.까지 제출", "2026-12-31 (D-20)"),
    ("25년 12월 31일까지 신청한 분에 한함", "2025-12-31 (지남)"),
    ("2026년 12월 말일까지", "2026-12-31 (D-20)"),
    ("2월 말일까지 신청", "2027-02-28 (D-79, 연도가 없어 2027년으로 봄)"),
    ("12월 말까지 납부", "2026-12-31 (D-20, 연도가 없어 2026년으로 봄)"),
    ("이달 말까지 납부", "2026-12-31 (D-20, 연도가 없어 2026년으로 봄)"),
])
def test_common_bill_date_notations(doc, expected):
    assert when(doc) == f"- 언제까지: {expected}"


@pytest.mark.parametrize("doc", [
    "버전 3.5까지 지원합니다.", "평점 4.5(만점 5.0) 이상", "정원의 1/2까지 감면 신청 가능", "전화 02.123.4567",
    "금액 1,234.56원", "IP 주소 10.0.0.1까지 허용", "3/4분기까지 신청", "3.5.1항 신청 마감", "2/3 이상 찬성 시까지 신청",
])
def test_numbers_that_are_not_dates(doc):
    assert when(doc) == NONE and "다른 날짜" not in card(doc)


# ---------------------------------------------------------------- 4. 연도 추정
def test_yearless_deadline_stays_nearest_year_with_a_hedge():
    # v0.1.4와 같음: 지난 날짜로 추정되면 다음 해로 넘기지 않고 '연도 확인'을 붙인다(날짜를 지어내지 않는다).
    assert when("납부기한: 6. 30.까지") == "- 언제까지: 2026-06-30 (164일 전으로 보임 — 연도 확인)"
    assert when("10월 11일까지 제출") == "- 언제까지: 2026-10-11 (61일 전으로 보임 — 연도 확인)"
    assert when("제출 기한: 10월 말까지") == "- 언제까지: 2026-10-31 (41일 전으로 보임 — 연도 확인)"
    assert when("9월 말까지 신청") == "- 언제까지: 2026-09-30 (72일 전으로 보임 — 연도 확인)"


# ---------------------------------------------------------------- 4-1. 독립 심사 2차 지적(2026-12-12): 지어낸 날짜 금지
def test_weekday_must_match_the_year():
    assert when("3.2(월)까지 제출") == "- 언제까지: 2026-03-02 (284일 전으로 보임 — 연도 확인)"  # 2027-03-02는 화요일
    assert when("12.20(수)까지") == NONE and "다른 날짜" not in card("12.20(수)까지")  # 맞는 해가 없으면 읽지 않음


@pytest.mark.parametrize("doc", ["수도요금은 12/31까지 납부 바랍니다.", "12/31 22시까지", "분할 납부는 기한 내 세액의 1/2까지 가능합니다.",
                                 "마감 임박! 현재 정원의 2/3까지 찼습니다.", "재적 2/3(수) 이상 찬성 시 마감", "신청은 정원의 1/2(화)까지",
                                 "모바일 앱(버전 25.3.1 이상)에서 납부할 수 있습니다.", "버전 25.3.1. 이상 신청 가능", "v26.1.2. 까지 지원"])
def test_fractions_versions_and_bare_slash_dates_are_not_dates(doc):
    assert when(doc) == NONE and "다른 날짜" not in card(doc)


def test_due_cue_does_not_leak_to_the_next_line():
    doc = "납기 후 연체료 2% 가산\n검침일: 12. 5.\n사용기간: 11. 1. ~ 11. 30."
    assert when(doc) == NONE
    assert when("납기 후 금액: 2027. 1. 15.") == NONE


def test_only_the_date_next_to_until_is_the_deadline_for_bare_dates():
    doc = "10.3(토) 체육대회 사진 신청은 12/18(금)까지"
    assert when(doc) == "- 언제까지: 2026-12-18 (D-7, 연도가 없어 2026년으로 봄)"
    assert "2026-10-03" in other(doc)
    doc2 = "12/31까지 납부하지 않으면 미납 시 1/10(일) 단수 예정"
    assert when(doc2) == NONE and "2027-01-10" in other(doc2)


def test_contact_lines_with_reference_words_keep_real_phones():
    for ln in ["관리번호 2026-0012 담당 042-611-2114", "고지번호 123456 (문의 126)", "문의 126",
               "사업자등록번호 123-45-67890 대표전화 1588-1300", "고시 제2026-12호 관련 문의처 (042) 611-2114"]:
        assert run(ln)["todo_card"]["contacts"] == [ln]


@pytest.mark.parametrize("doc", [
    "[Web발신] [유성구청] 주민세 납부기한은 12.31(목)입니다. 위택스 또는 ARS 142211로 납부하세요.",
    "[Web발신] [국민건강보험] 올해 건강검진을 아직 받지 않으셨습니다. 12.31(목)까지 받으세요. 문의 1577-1000",
    "[Web발신] [우체국] 등기우편 배달 예정(12.14). 부재 시 우체국 보관. 문의 1588-1300",
])
def test_official_looking_sms_without_short_link_gets_no_caution(doc):
    assert "주의:" not in card(doc)


def test_due_label_marks_only_the_date_right_after_it():
    doc = "전기요금 청구서 사용기간 2026.11.01~2026.11.30 납기일 2026.12.25 청구금액 48,210원 고객센터 123"
    assert when(doc) == "- 언제까지: 2026-12-25 (D-14)"
    doc2 = "25. 1. 1. 개정 / 납부기한 26. 12. 31."
    assert when(doc2) == "- 언제까지: 2026-12-31 (D-20)" and "2025-01-01" in other(doc2)
    doc3 = "관리비 납부 안내\n납기일: 12.31(목)\n납기 후 연체료 2% 가산\n사용기간: 11. 1. ~ 11. 30."
    assert when(doc3) == "- 언제까지: 2026-12-31 (D-20, 연도가 없어 2026년으로 봄)"


def test_item_number_plus_days_is_not_a_date():
    assert "다른 날짜" not in card("3. 30일 이내에 이의신청을 할 수 있습니다.") and "2027-03-30" not in card("3. 30일 이내에 이의신청")
    assert "다른 날짜" not in card("1. 10일 이내 납부")


def test_recently_passed_yearless_deadline_stays_hedged():
    assert when("서류는 12월 5일까지 제출") == "- 언제까지: 2026-12-05 (6일 전으로 보임 — 연도 확인)"


def test_year_words_are_read():
    assert when("재발급 신청은 내년 6월 30일까지") == "- 언제까지: 2027-06-30 (D-201, 연도가 없어 2027년으로 봄)"
    assert "2026-12-31 (D-20" in when("올해 12월 31일까지 신청")
    assert "2025-12-31" in when("작년 12월 31일까지 신청한 분")


def test_non_deadline_yearless_date_stays_nearest():
    assert "2026-11-30" in other("행사일: 11월 30일(월)")


# ---------------------------------------------------------------- 5. 상대 기한은 계산하지 않는다
@pytest.mark.parametrize("doc", [
    "통지서를 받은 날부터 90일 이내에 이의신청을 할 수 있습니다.",
    "서류는 수령 후 14일 이내 제출하시기 바랍니다.",
    "출생 후 1개월 이내에 신고하여야 합니다.",
])
def test_relative_deadlines_are_quoted_not_computed(doc):
    w = when(doc)
    assert w == f"- 언제까지: 「{doc}」 {RELATIVE_TAIL}"
    assert "D-" not in w and "202" not in w


@pytest.mark.parametrize("doc", ["최근 6개월 이내 촬영한 여권용 사진 1매", "발급일로부터 3개월 이내 발급한 주민등록등본 1부"])
def test_document_freshness_phrases_are_not_deadlines(doc):
    assert when(doc) == NONE


# ---------------------------------------------------------------- 6. 문의처에 계좌·고시 번호가 섞이지 않는다
NOT_CONTACT_LINES = ["가상계좌: 농협 790-1234-5678-90 (예금주: ○○시청)", "○○시 고시 제2026-1234호에 따라 부과합니다.",
                     "전자납부번호 0100-1234-5678-9012", "납부 계좌: 농협 301-0123-4567-01",
                     "사업자등록번호 123-45-67890", "문서번호: 세무과-1234-5678", "계좌 012-345-6789 (예금주 홍길동)"]


def test_account_and_reference_numbers_are_not_contacts():
    assert run("\n".join(NOT_CONTACT_LINES))["todo_card"]["contacts"] == "못 찾음"
    real = "문의: ○○구청 세무1과 02-123-4567"
    assert run("\n".join(NOT_CONTACT_LINES + [real]))["todo_card"]["contacts"] == [real]
    assert run("☎ 1588-0000 / 055-359-5124~5")["todo_card"]["contacts"] == ["☎ 1588-0000 / 055-359-5124~5"]
    assert run("※ 문의전화 : 동구청 세무2과 자동차세 담당 ☎(062) 608-3114,3115")["todo_card"]["contacts"] != "못 찾음"


# ---------------------------------------------------------------- 7. 사기 의심 문자
def test_scam_sms_gets_a_caution_line_on_top():
    r = run(SCAM_SMS)
    c = r["todo_card_markdown"]
    assert c.splitlines()[0] == "> " + CAUTION
    assert "**할 일 카드** (기준일 2026-12-11)" in c and "- 언제까지: 2026-12-12 (D-1" in c
    assert r["caution"] == CAUTION


@pytest.mark.parametrize("doc", [
    S3,
    "신청은 학교 홈페이지에서 12월 18일까지 하시기 바랍니다.",
    "납부방법은 위택스(www.wetax.go.kr), 가상계좌 입금으로 가능합니다.\n문의: ○○구청 세무1과 02-123-4567",
])
def test_ordinary_notices_get_no_caution(doc):
    r = run(doc, "2026-12-15")
    assert "주의:" not in r["todo_card_markdown"] and "caution" not in r


# ---------------------------------------------------------------- 8. 긴 입력: 빨리 끝나고 응답이 작다
N = MAX_CHARS
LONG_SHAPES = {
    "item_numbers": "1. " * (N // 3),
    "short_dates": "12. 31. " * (N // 8),
    "open_ranges": "12. 31. ~ " * (N // 10),
    "amounts": "1,000원 " * (N // 7),
    "phones": "02-123-4567 " * (N // 12),
    "spaces_after_date": "납부기한: 2026. 12. 31." + " " * (N - 100) + "까지",
    "spaces_before_date": "납부기한:" + " " * (N - 100) + "2026. 12. 31.까지",
    "full_dates": "2026. 12. 31.까지 " * (N // 16),
    "slashes": "12/31 " * (N // 6),
    "bare_dots": "12.31(목) " * (N // 9),
    "relative": "받은 날부터 30일 이내 " * (N // 14),
    "parens": "12. 31.(" * (N // 8),
    "many_phone_lines": "문의 02-123-4567\n" * (N // 15),
    "many_doc_lines": "제출 서류\n- 신분증\n" * (N // 12),
    "many_date_lines": "\n".join(f"{m}월 {d}일까지 제출" for m in range(1, 13) for d in range(1, 29)) * 20,
}
RESPONSE_CHARS_MAX = 60000


@pytest.mark.parametrize("name", sorted(LONG_SHAPES))
def test_long_inputs_finish_fast_and_stay_small(name):
    assert len(LONG_SHAPES[name]) <= N
    t0 = time.perf_counter()
    r = run(LONG_SHAPES[name])
    assert time.perf_counter() - t0 < TIME_LIMIT
    assert "error" not in r
    assert len(json.dumps(r, ensure_ascii=False)) < RESPONSE_CHARS_MAX


def test_over_limit_input_is_refused_in_korean():
    r = run("가" * (N + 1))
    assert "너무 깁니다" in r["error"] and r["todo_card_markdown"] == r["error"]


def test_long_lists_are_capped_with_a_count():
    r = run("\n".join(f"문의 {i}팀 02-123-{4000 + i}" for i in range(3000)))
    line = [ln for ln in r["todo_card_markdown"].splitlines() if ln.startswith("- 어디에 묻나")][0]
    assert line.endswith("외 2990줄")
    assert len(r["todo_card"]["contacts"]) == 50 and r["todo_card"]["omitted"]["contacts"] == 2950


# ---------------------------------------------------------------- 9. MCP 서버: 금액 도구·긴 문서
def test_server_format_amount_answers_in_korean_for_bad_numbers():
    import server
    assert server.format_amount(1250000) == "금1,250,000원(금일백이십오만원)"
    assert server.format_amount(113560) == "금113,560원(금일십일만삼천오백육십원)"
    for bad in (-1, 10 ** 16, 10 ** 5000, True):
        out = server.format_amount(bad)
        assert out.startswith("금액은 0 이상") and "Exceeds" not in out


def test_server_refuses_too_long_documents_in_korean():
    import server
    long_doc = "가" * (server.MAX_DOC_CHARS + 1)
    assert "너무 깁니다" in server.check_official_document(long_doc)["result_table_markdown"]
    assert "너무 깁니다" in server.fix_official_document(long_doc)["note"]


# ---------------------------------------------------------------- 독립 심사 3차 재심(2026-12-12)
def test_weekday_typo_does_not_push_the_date_to_a_far_year():
    assert when("관리비는 12.31(금)까지 납부해 주세요.") == NONE  # 2027-12-31(금)은 385일 뒤 — 읽지 않는다
    assert when("3.2(월)까지 제출") == "- 언제까지: 2026-03-02 (284일 전으로 보임 — 연도 확인)"
    assert "2027-02-10" in other("미운영기간: 공휴일, 2/10(수)", "2026-12-02")


def test_line_start_number_and_day_with_until_is_read_like_v014():
    assert when("12. 18일까지 신청서를 제출해 주세요.") == "- 언제까지: 2026-12-18 (D-7, 연도가 없어 2026년으로 봄)"
    assert when("1. 5일까지 납부하세요.") == "- 언제까지: 2027-01-05 (D-25, 연도가 없어 2027년으로 봄)"
    assert "다른 날짜" not in card("3. 30일 이내에 이의신청을 할 수 있습니다.")


def test_account_word_lines_with_a_real_phone_stay_contacts():
    for ln in ["계좌 신고: 위택스 또는 세무과 042-611-2345", "입금 확인: 관리사무소 042-987-6543 (계좌 변경 시 연락)"]:
        assert run(ln)["todo_card"]["contacts"] == [ln]
    for ln in ["입금 계좌: 농협 790-1234-5678-90", "계좌 012-345-6789 (예금주 홍길동)", "납부계좌: 농협 301-0123-4567-89 예금주 한빛아파트"]:
        assert run(ln)["todo_card"]["contacts"] == "못 찾음"
