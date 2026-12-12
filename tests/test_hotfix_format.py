"""독립 심사 3차(2026-12-11)가 v0.1.4에서 찾은 자동 수정 오류: 시각 범위, 줄 첫머리 날짜, 발신명의 뒤 끝 표시, 주소·파일 속 날짜."""
from __future__ import annotations

import pytest

from gongmun import check_document, fix_document


def _fixed(text: str, kind: str = "공문") -> str:
    return fix_document(text, kind)["fixed_text"]


def _findings(text: str, rule: str, kind: str = "공문") -> list[dict]:
    return [f for f in check_document(text, kind)["findings"] if f["rule_id"] == rule]


# ---------------------------------------------------------------- 1. 시각
@pytest.mark.parametrize("src, want", [
    ("회의는 오후 2시~4시에 엽니다.  끝.", "회의는 14:00~16:00에 엽니다.  끝."),
    ("회의는 오후 2시 ~ 4시 30분에 엽니다.  끝.", "회의는 14:00 ~ 16:30에 엽니다.  끝."),
    ("교육은 오후 2시부터 4시까지입니다.  끝.", "교육은 14:00부터 16:00까지입니다.  끝."),
    ("교육은 오전 9시~1시입니다.  끝.", "교육은 09:00~13:00입니다.  끝."),
    ("교육은 오전 9시~11시입니다.  끝.", "교육은 09:00~11:00입니다.  끝."),
    ("교육은 오전 10시~12시입니다.  끝.", "교육은 10:00~12:00입니다.  끝."),
    ("토론은 9시 30분 ~ 12시입니다.  끝.", "토론은 09:30 ~ 12:00입니다.  끝."),
    ("토론은 9시 30분 ~ 5시입니다.  끝.", "토론은 09:30 ~ 17:00입니다.  끝."),
    ("접수는 10시~오후 2시입니다.  끝.", "접수는 10:00~14:00입니다.  끝."),
])
def test_time_range_inherits_ampm(src: str, want: str) -> None:
    assert _fixed(src) == want


@pytest.mark.parametrize("src", [
    "만찬은 저녁 7시 30분에 엽니다.  끝.",
    "밤 10시 30분에 소등합니다.  끝.",
    "접수는 1시 30분에 시작합니다.  끝.",
    "교육은 1시 30분 ~ 3시입니다.  끝.",
    "자유 시간은 2시~오후 4시입니다.  끝.",
    "야간 근무는 오후 11시~1시입니다.  끝.",
    "행사는 저녁 7시~9시입니다.  끝.",
])
def test_unclear_time_is_flagged_but_not_auto_fixed(src: str) -> None:
    assert _fixed(src) == src
    assert _findings(src, "TIME-01"), "지적은 남아야 한다"
    assert not any(f["auto_fix"] for f in _findings(src, "TIME-01"))


def test_daypart_time_suggestion_covers_the_word() -> None:
    f = _findings("만찬은 저녁 7시 30분에 엽니다.  끝.", "TIME-01")[0]
    assert (f["original"], f["suggestion"]) == ("저녁 7시 30분", "19:30")
    f = _findings("밤 10시 30분에 소등합니다.  끝.", "TIME-01")[0]
    assert (f["original"], f["suggestion"]) == ("밤 10시 30분", "22:30")


def test_bare_afternoon_like_hour_offers_both_readings() -> None:
    f = _findings("접수는 1시 30분에 시작합니다.  끝.", "TIME-01")[0]
    assert f["suggestion"] == "01:30 또는 13:30" and f["display"] == "위반"


def test_clear_times_still_auto_fixed() -> None:
    assert _fixed("회의는 오후 2시에, 접수는 9시 30분에, 마감은 14시 30분에 합니다.  끝.") == \
        "회의는 14:00에, 접수는 09:30에, 마감은 14:30에 합니다.  끝."


def test_number_unit_is_not_joined_into_a_word() -> None:
    r = check_document("밤 10시 소등합니다.  끝.", "공문")
    assert not [f for f in r["findings"] if f["rule_id"] == "WORD-01"]


# ---------------------------------------------------------------- 2. 줄 첫머리 날짜
SCHEDULE = ("1. 일정\n12. 15.(화) 개회식\n12. 16.(수) 분임 토의\n12. 17. 폐회식\n2. 장소: 대강당\n\n"
            "<유의 사항>\n1. 신분증을 지참합니다.\n2. 주차는 지하 2층을 이용합니다.  끝.")


def test_line_start_date_is_not_an_item_number() -> None:
    assert not _findings(SCHEDULE, "ITEM-02") and not _findings(SCHEDULE, "ITEM-01")
    assert _fixed(SCHEDULE) == SCHEDULE


@pytest.mark.parametrize("line", ["12. 15.(화) 개회식", "12. 15(화) 개회식", "12. 15. ~ 12. 17. 연수", "26. 12. 15. 개회식"])
def test_line_start_date_forms(line: str) -> None:
    text = f"1. 일정\n{line}\n2. 장소: 대강당.  끝."
    assert not _findings(text, "ITEM-02")
    assert _fixed(text) == text


def test_item_numbers_still_checked() -> None:
    text = "1. 목적\n3. 일정\n4. 장소.  끝."
    assert [f["suggestion"] for f in _findings(text, "ITEM-02")][:1] == ["2."]
    text = "1. 목적\n2. 일정\n1. 장소.  끝."  # 제목 줄 없이 되돌아간 번호는 여전히 지적
    assert _findings(text, "ITEM-02")


# ---------------------------------------------------------------- 3. 끝 표시
SENT = "1. 관련: 총무과-1234\n2. 아래와 같이 안내합니다.\n붙임  계획서 1부.  끝.\n\n○○시장\n\n수신자  각 부서장"


def test_end_mark_before_sender_name_is_found() -> None:
    assert not _findings(SENT, "END-01") and not _findings(SENT, "END-02")
    assert _fixed(SENT) == SENT


@pytest.mark.parametrize("sender", ["○○시장", "행정안전부장관", "△△초등학교장 (직인생략)", "○○교육감", "○ ○ 군 수"])
def test_end_mark_added_to_body_not_to_sender(sender: str) -> None:
    text = f"1. 안내합니다.\n2. 협조 바랍니다.\n\n{sender}"
    assert _fixed(text) == f"1. 안내합니다.\n2. 협조 바랍니다.  끝.\n\n{sender}"


def test_double_end_mark_with_period_is_flagged_and_fixed() -> None:
    text = "1. 안내합니다.  끝. 끝."
    assert [f["original"] for f in _findings(text, "END-02")] == ["끝. 끝."]
    assert _fixed(text) == "1. 안내합니다.  끝."


def test_middle_line_end_word_is_still_not_an_end_mark() -> None:
    text = "1. 회의 끝\n2. 다음 안건을 논의합니다."
    assert _findings(text, "END-01")


# ---------------------------------------------------------------- 4. 주소·파일 이름·문서 번호 속 날짜
def test_dates_inside_url_file_name_doc_number_are_left_alone() -> None:
    text = ("1. 누리집(https://www.example.go.kr/notice/2026.12.11/view)을 봅니다.\n"
            "2. 파일 계획서_2026-12-11.hwp, 2026.12.11.hwp를 냅니다.\n"
            "3. 문서 총무과-2026-12-11 참고, 접수일 2026.12.11.  끝.")
    hits = _findings(text, "DATE-02")
    assert [(f["line"], f["original"]) for f in hits] == [(3, "2026.12.11.")]
    assert _fixed(text).splitlines()[:2] == text.splitlines()[:2]
    assert _fixed(text).splitlines()[2] == "3. 문서 총무과-2026-12-11 참고, 접수일 2026. 12. 11.  끝."


def test_bare_low_range_keeps_grade_but_corrects_suggestion() -> None:
    text = "운영 시간은 9시~5시입니다.  끝."
    fs = _findings(text, "TIME-01")
    assert [(f["suggestion"], f["display"], f["auto_fix"]) for f in fs] == [("09:00", "참고", False), ("17:00", "참고", False)]
    assert _fixed(text) == text


def test_triple_end_mark() -> None:
    assert _fixed("1. 안내합니다.  끝. 끝. 끝.") == "1. 안내합니다.  끝."


def test_hotfix_rules_stay_fast_on_long_input() -> None:
    import time
    n = 4000
    cases = ["끝. " * n + "x", "끝. " * n, "http://a 2026.1.1 " * n, "2026.1.1" * n, "12. 15.(화) 가\n" * n,
             "오후 2시~4시 " * n, "저녁 7시 " * n, "○○시장\n" * n]
    for c in cases:
        t0 = time.perf_counter()
        check_document(c, "공문")
        assert time.perf_counter() - t0 < 5, c[:20]


def test_sender_name_with_seal_line() -> None:
    text = "1. 안내합니다.\n붙임  계획서 1부.  끝.\n\n○○초등학교장\n(직인생략)\n\n수신자  학부모"
    assert not _findings(text, "END-01") and _fixed(text) == text


# ---------------------------------------------------------------- 독립 심사 재검(119개 입력)에서 나온 회귀·공통 오류
ITEMS_1_TO_9 = "".join(f"{i}. 항목\n" for i in range(1, 10))


@pytest.mark.parametrize("line10", ["10. 12. 31.까지 결과를 제출한다.", "10. 1. 1.부터 시행한다."])
def test_item_ten_followed_by_a_date_stays_an_item(line10: str) -> None:
    text = ITEMS_1_TO_9 + line10 + "\n11. 그 밖의 사항은 따로 정한다.\n  끝."
    assert not _findings(text, "ITEM-02") and _fixed(text) == text


def test_bullet_hyphen_on_next_line_is_not_a_time_range() -> None:
    text = "1. 접수 마감: 오후 6시\n- 9시 이전 접수분은 당일 처리합니다.\n  끝."
    assert _fixed(text) == "1. 접수 마감: 18:00\n- 9시 이전 접수분은 당일 처리합니다.\n  끝."


@pytest.mark.parametrize("text, want", [
    ("1. 일시 2026. 12. 15.(화)\n2. 장소 시청 대회의장", "1. 일시 2026. 12. 15.(화)\n2. 장소 시청 대회의장  끝."),
    ("1. 안내합니다.\n참석 대상\n각 부서장", "1. 안내합니다.\n참석 대상\n각 부서장  끝."),
])
def test_body_line_ending_like_a_title_is_not_a_sender(text: str, want: str) -> None:
    assert _fixed(text) == want


def test_date_ranges_are_fixed_on_both_sides_or_not_at_all() -> None:
    text = "신청: 2026.12.1-2026.12.15, 운영: 2026/12/15-2026/12/20, 2026-12-01-2026-12-15  끝."
    assert _fixed(text) == ("신청: 2026. 12. 1.-2026. 12. 15., 운영: 2026. 12. 15.-2026. 12. 20., "
                            "2026. 12. 1.-2026. 12. 15.  끝.")


@pytest.mark.parametrize("text", [
    "교육 기간: 2026. 12. 15.-12. 20.\n접수: 2026. 12. 1.-2026. 12. 10.  끝.",
    "기준일: 2026. 12. 15./2026. 12. 16. 중 택일, 2026. 12. 15.-16.  끝.",
])
def test_correct_dates_before_hyphen_or_slash_are_left_alone(text: str) -> None:
    assert _fixed(text) == text and ".." not in _fixed(text)


@pytest.mark.parametrize("text", [
    "문의 사항은 아래로 연락하여 주시기 바랍니다.\n전화: 02-123-4567\n전자우편: abc@korea.kr  끝.",
    "신청 안내\n접수 기간: 2026. 12. 15.(화)~12. 20.(일)\n접수 방법: 전자우편\n시행 시기: 2027. 1. 1.  끝.",
    "협조하여 주시기 바랍니다.  끝.\n\n국무총리",
    "협조하여 주시기 바랍니다.  끝.\n\nOO시장",
    "협조하여 주시기 바랍니다.  끝.\n\n(주)한빛 대표이사",
    "협조하여 주시기 바랍니다.  끝.\n\n○○시장 홍길동",
    "협조하여 주시기 바랍니다.  끝.\n\n○○대학교 총장 (직인생략)",
    "협조하여 주시기 바랍니다.  끝.\n\n서울특별시 ○○구청장\n(직인생략)\n\n수신자 각 동장",
    "협조하여 주시기 바랍니다.  끝.\n\n※ 문의: 총무과 김철수(02-123-4567)",
    "협조하여 주시기 바랍니다.\u00a0끝.",
    "협조하여 주시기 바랍니다.\u3000끝.",
    "안내합니다." + " " * 200 + "끝.",
])
def test_end_mark_is_never_added_twice(text: str) -> None:
    assert not _findings(text, "END-01")
    assert _fixed(text) == text


def test_end_word_in_running_text_is_still_not_an_end_mark() -> None:
    text = "사업이 올해 말로 끝. 내년부터는 새 사업을 시작합니다.\n자세한 내용은 붙임을 참고하시기 바랍니다."
    assert _fixed(text) == text + "  끝."


def test_many_repeated_end_marks_fixed_in_one_pass() -> None:
    once = _fixed("안내합니다. " + "끝. " * 300)
    assert once.count("끝") == 1 and _fixed(once) == once


@pytest.mark.parametrize("text", [
    "1. 목적\n2. 대상\n3. 방법\n\n세부 일정\n1. 12. 15.(화) 접수 시작\n2. 서류 심사\n3. 12. 24.(목) 결과 발표\n  끝.",
    "1. 대상\n  가. 본청\n  나. 사업소\n\n제출 방법\n  가. 서면\n  나. 온라인\n  끝.",
])
def test_second_list_after_heading_is_not_renumbered(text: str) -> None:
    assert not _findings(text, "ITEM-02") and _fixed(text) == text


def test_repeated_end_mark_glued_to_text_is_fixed_in_one_pass() -> None:
    once = _fixed("1. 안내합니다.끝. 끝.")
    assert once == "1. 안내합니다.  끝." and _fixed(once) == once


def test_end_mark_before_sender_and_approval_block_without_recipient_line() -> None:
    text = ("1. 관련: 총무과-1234(2026. 12. 1.)\n2. 아래와 같이 안내합니다.\n\n붙임  계획서 1부.  끝.\n\n○○시장\n\n"
            "주무관 김민수  팀장 이서연  과장 박준호\n협조자\n시행 총무과-5678 (2026. 12. 10.)  접수\n"
            "우 12345 ○○시 중앙로 1 / www.example.go.kr\n전화 02-123-4567 / 전송 02-123-4568 / abc@korea.kr / 공개")
    assert not _findings(text, "END-01") and _fixed(text) == text


@pytest.mark.parametrize("tail", ["\u00a0", "\u3000", " \u00a0 ", "\u00a0\n"])
def test_end_mark_followed_by_other_space_characters(tail: str) -> None:
    text = "협조하여 주시기 바랍니다.  끝." + tail
    once = _fixed(text)
    assert once.count("끝") == 1 and _fixed(once) == once and not _findings(text, "END-01")


# ---------------------------------------------------------------- 본문 중간 줄의 '… 끝.'은 끝 표시가 아니다(v0.1.4와 같게)
@pytest.mark.parametrize("text", [
    "1. 접수 일정\n  가. 접수 시작: 12. 15.(화)\n  나. 접수 끝.\n  다. 심사: 12. 20.(일)\n  라. 발표: 12. 24.(목)",
    "1. 개회\n2. 행사 끝.\n3. 기념 촬영\n4. 오찬",
    "12. 15.(화) 접수 시작\n12. 20.(일) 접수 끝.\n12. 24.(목) 결과 발표\n장소: 시청 누리집",
    "1. 신청 방법: 방문\n2. 접수 기간 끝.\n\n담당 부서\n총무과\n기획과\n감사과",
    "회의 끝.\n\n참석자: 김민수, 이서연\n불참자: 박준호\n다음 회의: 2027. 1. 5.(화) 14:00\n장소: 소회의실",
])
def test_word_end_in_a_middle_line_does_not_count_as_end_mark(text: str) -> None:
    assert _findings(text, "END-01")
    assert _fixed(text) == text + "  끝."


@pytest.mark.parametrize("text", [
    ("1. 관련: 총무과-1234\n\n붙임  교육 계획서 1부.  끝.\n\n○○시장\n\n주무관 김민수  팀장 이서연  과장 박준호\n"
     "시행 총무과-5678 (2026. 12. 10.)  접수\n우 12345 ○○시 중앙로 1 / www.example.go.kr\n전화 02-123-4567 / 공개"),
    "협조하여 주시기 바랍니다.  끝.\u00a0",
    "붙임  1. 계획서 1부.  끝.\n      2. 예산서 1부.\n      3. 명단 1부.",
    "협조하여 주시기 바랍니다. 끝.\n\n○○시장",
    "1. 안내합니다.\n끝.\n\n○○시장 홍길동",
])
def test_proper_end_mark_before_tail_lines_still_counts(text: str) -> None:
    assert not _findings(text, "END-01") and _fixed(text).count("끝") == text.count("끝")
