"""규칙 목록과 근거 조문. 조문 문구는 국가법령정보센터 원문(2026-12-01 열람, 2026-12-10 본부 재대조)을 그대로 옮겼고,
일부만 옮긴 조문은 '(발췌)'와 생략 표시(…)를 붙였다."""
from dataclasses import dataclass

LAW_URL_REG = "https://www.law.go.kr/법령/행정업무의운영및혁신에관한규정"
LAW_URL_RULE = "https://www.law.go.kr/법령/행정업무의운영및혁신에관한규정시행규칙"
LAW_URL_KOREAN = "https://www.law.go.kr/법령/국어기본법"
DICT_URL = "https://www.korean.go.kr/front/imprv/refineList.do?mn_id=158"

BASIS_DATE = (
    "「행정업무의 운영 및 혁신에 관한 규정」 제7조제5항: 문서에 쓰는 날짜는 숫자로 표기하되, "
    "연ㆍ월ㆍ일의 글자는 생략하고 그 자리에 온점을 찍어 표시하며, 시ㆍ분은 24시각제에 따라 숫자로 "
    "표기하되, 시ㆍ분의 글자는 생략하고 그 사이에 쌍점을 찍어 구분한다. 다만, 특별한 사유가 있으면 "
    "다른 방법으로 표시할 수 있다."
)
BASIS_ITEM = (
    "「행정업무의 운영 및 혁신에 관한 규정 시행규칙」 제2조제1항: 공문서(이하 “문서”라 한다)의 내용을 둘 이상의 "
    "항목으로 구분할 필요가 있으면 그 항목을 순서(항목 구분이 숫자인 경우에는 오름차순, 한글인 경우에는 가나다순을 "
    "말한다)대로 표시하되, 상위 항목부터 하위 항목까지 1., 가., 1), 가), (1), (가), ①, ㉮의 형태로 표시한다. 다만, "
    "필요한 경우에는 □, ○, -, ㆍ 등과 같은 특수한 기호로 표시할 수 있다."
)
BASIS_AMOUNT = (
    "「행정업무의 운영 및 혁신에 관한 규정 시행규칙」 제2조제2항: 문서에 금액을 표시할 때에는 「행정업무의 운영 및 "
    "혁신에 관한 규정」(이하 “영”이라 한다) 제7조제4항에 따라 아라비아 숫자로 쓰되, 숫자 다음에 괄호를 하고 다음과 "
    "같이 한글로 적어야 한다. (예시) 금113,560원(금일십일만삼천오백육십원)"
)
BASIS_END = (
    "「행정업무의 운영 및 혁신에 관한 규정 시행규칙」 제4조제5항제1호(발췌): … 본문의 내용(본문에 붙임이 있는 경우에는 "
    "붙임을 말한다)의 마지막 글자에서 한 글자 띄우고 “끝” 표시를 한다."
)
BASIS_ATTACH = (
    "「행정업무의 운영 및 혁신에 관한 규정 시행규칙」 제4조제4항: 문서에 다른 서식 등이 첨부되는 경우에는 "
    "본문의 내용이 끝난 줄 다음에 “붙임” 표시를 하고 첨부물의 명칭과 수량을 적되, 첨부물이 두 가지 이상인 "
    "경우에는 제2조제1항에 따라 항목을 구분하여 표시하여야 한다."
)
BASIS_EASY = (
    "「국어기본법」 제14조제1항: 공공기관등은 공문서등을 일반 국민이 알기 쉬운 용어와 문장으로 써야 하며, "
    "어문규범에 맞추어 한글로 작성하여야 한다. 다만, 대통령령으로 정하는 경우에는 괄호 안에 한자 또는 "
    "다른 외국 글자를 쓸 수 있다. / 「행정업무의 운영 및 혁신에 관한 규정」 제7조제2항(발췌): … 일반화되지 않은 "
    "약어와 전문용어 등의 사용을 피하여 이해하기 쉽게 작성하여야 한다."
)
BASIS_CHECK = (
    "이 도구의 확인 규칙(법정 표기 규칙이 아님): 달력에 없는 날짜(예: 2. 30.)·시각(예: 오후 25시)이나 날짜와 맞지 않는 "
    "요일은 표기 이전에 내용이 틀렸을 수 있어, 자동으로 고치지 않고 '확인 필요'로 알립니다. 날짜·시각 표기 방법의 근거: "
) + BASIS_DATE
BASIS_DATE_STYLE = (
    BASIS_DATE + " / 온점 뒤 띄어쓰기·월·일 앞 0 생략(2026. 12. 1.)은 조문에 없는 관행입니다. 행정안전부 「행정업무운영 편람」의 "
    "날짜 예시(2011. 12. 12., 1980. 3. 8.)가 이렇게 쓰고 교육청·인사혁신처 안내문도 같게 적어, 이것만 다른 표기는 '위반'이 아니라 '제안'으로 보여 줍니다."
)
BASIS_DICT = "국립국어원 '다듬은 말'(2026-12-01 수집 18,344건, 저작권법 제24조의2에 따른 공공저작물 자유이용, 출처 표기)"


@dataclass(frozen=True)
class Rule:
    rule_id: str
    category: str  # 서식 | 쉬운말 | 확인
    title: str
    basis: str
    url: str


RULES = {
    r.rule_id: r
    for r in [
        Rule("DATE-01", "서식", "날짜에 연·월·일 글자를 씀", BASIS_DATE, LAW_URL_REG),
        Rule("DATE-02", "서식", "날짜 온점 표기 형식이 다름(0 붙임·붙여 씀·마지막 온점 빠짐)", BASIS_DATE_STYLE, LAW_URL_REG),
        Rule("DATE-03", "서식", "연도 없는 월·일 글자 표기", BASIS_DATE, LAW_URL_REG),
        Rule("TIME-01", "서식", "시각을 '시·분' 글자나 오전·오후로 씀", BASIS_DATE, LAW_URL_REG),
        Rule("DATE-04", "확인", "달력에 없는 날짜(확인 필요)", BASIS_CHECK, LAW_URL_REG),
        Rule("DATE-05", "확인", "날짜와 요일이 맞지 않음(확인 필요)", BASIS_CHECK, LAW_URL_REG),
        Rule("TIME-02", "확인", "있을 수 없는 시각(확인 필요)", BASIS_CHECK, LAW_URL_REG),
        Rule("ITEM-01", "서식", "항목 기호 단계를 건너뜀", BASIS_ITEM, LAW_URL_RULE),
        Rule("ITEM-02", "서식", "항목 기호 순서가 어긋남", BASIS_ITEM, LAW_URL_RULE),
        Rule("AMT-01", "서식", "금액 한글 병기 없음", BASIS_AMOUNT, LAW_URL_RULE),
        Rule("AMT-02", "서식", "금액 숫자와 한글이 서로 다름", BASIS_AMOUNT, LAW_URL_RULE),
        Rule("END-01", "서식", "본문 끝에 “끝” 표시 없음", BASIS_END, LAW_URL_RULE),
        Rule("END-02", "서식", "“끝” 앞에 한 글자 띄우지 않음", BASIS_END, LAW_URL_RULE),
        Rule("ATT-01", "서식", "붙임에 첨부물 수량이 없음", BASIS_ATTACH, LAW_URL_RULE),
        Rule("WORD-01", "쉬운말", "다듬은 말이 있는 외국어·어려운 말", BASIS_EASY + " / " + BASIS_DICT, DICT_URL),
        Rule("LATIN-01", "쉬운말", "한글 풀이 없이 쓴 로마자 약어·외국 글자", BASIS_EASY, LAW_URL_KOREAN),
    ]
}


def explain_rule(rule_id: str) -> dict:
    rule = RULES.get(rule_id.upper())
    if rule is None:
        return {"error": f"알 수 없는 규칙 번호: {rule_id}", "known": sorted(RULES),
                "message": "규칙 번호는 검사 결과 표의 '규칙' 칸에 있습니다(예: DATE-01, ITEM-02, END-01). "
                           "known에 있는 번호 하나를 넣어 다시 물어봐 주세요."}
    return {"rule_id": rule.rule_id, "category": rule.category, "title": rule.title, "basis": rule.basis, "url": rule.url}
