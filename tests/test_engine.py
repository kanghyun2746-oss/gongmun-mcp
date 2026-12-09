"""공문 통역사 엔진 회귀 시험. 기획서 '테스트 시나리오'의 기대 결과와 같은 값을 고정한다."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from gongmun import check_document, explain_received_notice, fix_document, format_amount  # noqa: E402
from gongmun.format_rules import amount_to_korean, korean_to_amount  # noqa: E402


def rules(text, kind="공문"):
    return [f["rule_id"] for f in check_document(text, kind)["findings"] if f["confidence"] in ("높음", "보통")]


def test_amount_korean_matches_law_example():
    assert format_amount(113560) == "금113,560원(금일십일만삼천오백육십원)"
    assert korean_to_amount("일십일만삼천오백육십") == 113560
    assert amount_to_korean(100000000) == "일억"


def test_date_and_time():
    r = rules("행사는 2026년 12월 15일 오후 2시 30분에 엽니다.  끝.")
    assert r.count("DATE-01") == 1 and r.count("TIME-01") == 1
    assert "DATE-02" in rules("관련: 2026.11.05.  끝.")
    assert rules("일시: 2026. 12. 15.(화) 14:30  끝.") == []


def test_item_order_and_skip():
    text = "1. 개요\n  가. 일시\n  다. 장소\n2. 예산\n  1) 운영비\n  끝."
    r = rules(text)
    assert "ITEM-02" in r and "ITEM-01" in r


def test_amount_mismatch_is_high():
    f = check_document("예산: 금250,000원(금이십만원)  끝.", "공문")["findings"]
    assert any(x["rule_id"] == "AMT-02" and x["confidence"] == "높음" for x in f)


def test_end_mark():
    assert "END-01" in rules("내용입니다.")
    assert "END-02" in rules("내용입니다.끝.")
    assert "END-01" not in rules("내용입니다.  끝.")


def test_easy_words_and_latin():
    r = rules("거버넌스 체계를 마련하고 MOU를 맺습니다.  끝.")
    assert "WORD-01" in r and "LATIN-01" in r
    assert "LATIN-01" not in rules("업무 협약(MOU)을 맺습니다.  끝.")
    assert "WORD-01" not in rules("다시 한번 안내합니다.  끝.")  # '다시'(dash) 오탐 방지
    assert "WORD-01" not in rules("자율점검표(체크리스트)를 수록했습니다.  끝.")  # 이미 병기
    assert "WORD-01" not in rules("웁살라 모니터링 센터와 협력합니다.  끝.")  # 기관 이름 안
    assert "LATIN-01" not in rules("SSG 닷컴과 협업합니다.  끝.")  # 상호(사전 뜻 갈림)


def test_deterministic():
    t = "2026년 12월 1일 오후 3시 플랫폼 거버넌스 AI 회의\n  나. 장소\n붙임  계획"
    outs = {str(check_document(t)) for _ in range(5)}
    assert len(outs) == 1


def test_fix_document_applies_only_safe_rules():
    t = "1. 일시: 2026년 12월 15일 오후 2시\n  가. 예산: 500,000원"
    fx = fix_document(t)
    assert "2026. 12. 15." in fx["fixed_text"] and "14:00" in fx["fixed_text"]
    assert "금500,000원(금오십만원)" in fx["fixed_text"]
    assert fx["fixed_text"].rstrip().endswith("끝.")


def test_result_table_and_common_acronyms():
    r = check_document("직원 대상 AI 교육과 MOU 체결을 추진합니다.  끝.")
    table = r["result_table_markdown"]
    assert "| 줄 | 표시 |" in table and "MOU" in table
    assert "| AI |" not in table  # 널리 쓰는 약어는 기본 '참고'
    strict = check_document("직원 대상 AI 교육을 추진합니다.  끝.", strict=True)
    assert any(f["original"] == "AI" and f["display"] == "제안" for f in strict["findings"])


def test_notice_todo_card():
    t = "건강검진 안내\n검진 기한: 2026. 12. 31.까지\n본인부담금 15,000원\n문의: 보건소 055-123-4567"
    r = explain_received_notice(t, base_date="2026-12-10")
    dl = r["todo_card"]["deadlines"]
    assert dl[0]["date"] == "2026-12-31" and dl[0]["d_day"] == 21
    assert r["todo_card"]["contacts"] != "못 찾음"


def test_settled_loanword_is_reference_unless_strict():
    # 표준국어대사전 표제어(굳은 외래어)는 기본 '참고', strict에서만 '제안'. 미등재어(거버넌스)는 기본에서도 '제안'.
    t = "디지털 플랫폼 거버넌스 구축"
    disp = {f["original"]: f["display"] for f in check_document(t, "보도자료")["findings"] if f["rule_id"] == "WORD-01"}
    assert disp.get("플랫폼") == "참고" and disp.get("거버넌스") == "제안"
    disp_s = {f["original"]: f["display"] for f in check_document(t, "보도자료", strict=True)["findings"]
              if f["rule_id"] == "WORD-01"}
    assert disp_s.get("플랫폼") == "제안"


def test_notice_skips_everyday_loanwords_and_keeps_hard_words():
    from gongmun import explain_received_notice
    text = "모바일 앱으로 예약하시면 원스톱 접수 창구에서 바로 검진받을 수 있습니다."
    res = explain_received_notice(text, "2026-12-15")
    words = [h["word"] for h in res["hard_words"]]
    assert "모바일 앱" not in words
    assert "원스톱" in words
    assert "- 원스톱: 국립국어원 다듬은 말 '한자리, 일괄'" in res["todo_card_markdown"]
