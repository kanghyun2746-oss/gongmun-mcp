"""쉬운 말 규칙: 국립국어원 '다듬은 말' 사전 대조(WORD-01)와 한글 풀이 없는 로마자(LATIN-01)."""
from __future__ import annotations

import json
import os
import re
from functools import lru_cache

from .format_rules import HIGH, LOW, MID, Finding, _line_index, _line_of

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "refined_words.json")

# 조사·어미(길이 긴 것부터 떼어 냄). 사전 표기 뒤에 이것만 붙어 있으면 같은 말로 본다.
JOSA = sorted(
    "은 는 이 가 을 를 의 에 에서 에게 께 으로 로 와 과 도 만 까지 부터 이다 입니다 이며 이고 이라 라는 이라는 "
    "하는 하고 하여 해 한 할 된 되는 되어 등 들 들이 들을 들의 들은 처럼 보다 마다 조차 이나 나 란 이란 에는 으로는 "
    "로는 에도 와의 과의 으로써 로써 적 적인 적으로 화 화된 화를 화의".split(),
    key=len,
    reverse=True,
)
# 표준국어대사전에 오른 일상 외래어로, 지적하면 오히려 방해가 되는 말(이 판의 정책 — 문서화된 예외).
ACCEPTED_LOANWORDS = {
    "컴퓨터", "인터넷", "버스", "택시", "뉴스", "텔레비전", "라디오", "카메라", "아파트", "커피", "에너지", "센터",
    "프로그램", "시스템", "데이터", "디지털", "온라인", "오프라인", "모바일", "서비스", "스마트폰", "홈페이지",
}
# 오탐 방지 목록: 고유어와 표기가 같은 말(다시=dash, 사인=死因/sign) + 일상에 굳은 짧은 외래어
# (실제 보도자료 20건 점검에서 확인, 2026-12-01).
NATIVE_HOMOGRAPHS = {"다시", "사인", "가스", "보스", "모드", "코드", "라인", "타입", "포인트", "대하여"}
# 사전 항목의 원어·뜻이 공문에서 흔히 쓰는 뜻과 다른 말(server→'메김 선수', rink→'경기장', pile→'첨모', pot→'모종 그릇',
# down parka→'오리털 파카', back up→'후방 대비', coat→'외투', card→'방안', Terminal→'단자'): 검사에서 지적하지 않는다
# (본부 체험 페이지 검수 2026-12-10). find_plain_word로 물으면 뜻이 다르다고 알려 준다.
SENSE_DROP = {"서버", "링크", "파일", "포트", "다운", "백업", "코트", "카드", "터미널"}
# 사전의 다듬은 말이 다른 뜻을 가리키거나(킥오프=축구 '먼저 차기') 전문 용어로 굳은 말(그래픽 처리 장치, 말라리아→학질)
# → '낮음'(참고)으로만 표시. 실제 보도자료 20건 손 검수에서 확인(2026-12-01).
# 에이전트: 사전 뜻은 '대리점·대리상'이라 'AI 에이전트'와 다름(실제 보도자료 60건 손 검수, 2026-12-10).
# 링크(link≠rink)·대하여(~에 대하여≠代하여): 실제 가정통신문 손 검수(2026-12-10)에서 뜻이 다른 풀이가 나온 말.
SENSE_SPLIT = {"킥오프", "그래픽", "말라리아", "에이전트", "링크", "대하여"} | SENSE_DROP
# 다듬은 말에 없는 자주 쓰는 약어의 기본 풀이(출처: 이 도구 기본표, 기관 표기와 다를 수 있음 → '보통' 확신도).
BASE_ACRONYMS = {
    "AI": "인공지능", "R&D": "연구 개발", "ESG": "환경·사회·지배 구조", "MOU": "업무 협약", "ICT": "정보 통신 기술",
    "IT": "정보 기술", "SNS": "누리 소통망", "CEO": "최고 경영자", "OECD": "경제협력개발기구", "GDP": "국내 총생산",
    "IoT": "사물 인터넷", "EU": "유럽 연합", "SMS": "문자 메시지", "VIP": "귀빈", "TF": "전담 조직", "VR": "가상 현실", "AR": "증강 현실", "DX": "디지털 전환", "AX": "인공지능 전환",
}
# 널리 쓰여 기관마다 판단이 갈리는 약어 — 기본은 참고, strict=True면 제안으로 올림(국어원 평가는 이들도 지적함)
COMMON_ACRONYMS = {"AI", "IT", "ICT", "SNS", "TV", "PC", "CEO"}
SAFE_LATIN = {"KM", "KG", "CM", "MM", "M", "KWH", "MW", "GW", "TV", "PC", "CCTV", "QR", "PDF", "URL", "API", "MCP"}


@lru_cache(maxsize=1)
def load_dict() -> dict:
    raw = json.load(open(DATA, encoding="utf-8"))
    return raw


def dict_meta() -> dict:
    return load_dict()["meta"]


def _strip_josa(token: str) -> str:
    for j in JOSA:
        if token.endswith(j) and len(token) - len(j) >= 2:
            return token[: -len(j)]
    return token


def find_plain_word(word: str) -> dict:
    if not word or not word.strip():
        return {"word": word, "refined": None, "source": "찾을 낱말을 넣어 주세요(예: 로드맵)."}
    entries = load_dict()["entries"]
    word = word.strip()
    key = word.replace(" ", "")
    e = entries.get(key) or entries.get(word.upper()) or entries.get(_strip_josa(key))
    if e is None and word.upper() in {k.upper() for k in BASE_ACRONYMS}:
        k = next(k for k in BASE_ACRONYMS if k.upper() == word.upper())
        return {"word": k, "refined": BASE_ACRONYMS[k], "source": "이 도구 기본 약어표(국립국어원 다듬은 말에 없음)"}
    if e is None:
        return {"word": word, "refined": None, "source": "국립국어원 다듬은 말에 없음"}
    out = {"word": e["surface"], "origin": e["origin"], "refined": e["refined"],
           "source": f"국립국어원 다듬은 말 {e['no']}번", "grade": e["grade"]}
    if e["surface"] in SENSE_DROP or e["surface"] in NATIVE_HOMOGRAPHS:
        out["note"] = (f"이 사전 항목은 원어 '{e['origin']}'의 뜻입니다. 공문에서 흔히 쓰는 뜻과 다를 수 있어 "
                       "검사에서는 이 말을 지적하지 않습니다.")
    return out


def top_candidates(refined: str, k: int = 2) -> str:
    """다듬은 말 후보를 앞에서 k개만(뜻이 여럿이면 ①번 뜻에서). 국어원 사전 순서를 그대로 따름."""
    first_sense = re.split(r"[②③④⑤]", refined)[0]
    first_sense = re.sub(r"^[①\s]+", "", first_sense)
    parts = [p.strip(" ,·") for p in re.split(r"[,，]", first_sense) if p.strip(" ,·")]
    return ", ".join(parts[:k]) if parts else refined


RE_EOJEOL = re.compile(r"[가-힣]+")
OPEN_Q, CLOSE_Q = "‘“「｢『<《", "’”」｣』>》"
NAME_SUFFIX = ("센터", "사업", "프로그램", "지원체계", "위원회", "대회", "기구", "연구소", "닷컴", "협의회", "재단", "공사",
               "위크", "포럼", "박람회", "페스티벌", "축제")
VERBISH_END = ("다", "고", "며", "해", "한", "하는", "된", "되는", "서", "니", "면", "게", "도록", "지만")
RE_K_PREFIX = re.compile(r"(?<![A-Za-z])K\s?-\s*(?:[가-힣A-Za-z]+\s+)?$")


def _bare_noun(tok: str) -> bool:
    return _strip_josa(tok) == tok and not tok.endswith(VERBISH_END)


def _name_context(text: str, s: int, e: int) -> bool:
    """고유한 이름·제목 안에 든 말인지(바꾸면 안 되는 경우): 따옴표·낫표 안, 또는 바로 뒤 어절이 기관·사업 이름 꼬리.
    보도자료 검증 표본(2026-12-01)의 오탐 대부분이 기관명·사업명·인용 제목이어서 둔 일반 규칙."""
    line_start = text.rfind("\n", 0, s) + 1
    before = text[max(line_start, s - 40):s]
    # 이미 '점검표(체크리스트)'처럼 쉬운 말 뒤 괄호 안에 원어로 병기한 경우
    if re.search(r"[가-힣]\s*\(\s*$", before) and re.match(r"\s*\)", text[e:e + 3]):
        return True
    after = text[e:e + 40].split("\n")[0]
    last_open = max(before.rfind(c) for c in OPEN_Q)
    last_close = max(before.rfind(c) for c in CLOSE_Q)
    if last_open > last_close and any(c in after for c in CLOSE_Q):
        return True
    if RE_K_PREFIX.search(before):  # 'K-조선 쇼케이스', 'K- 이니셔티브'처럼 K- 이름표가 붙은 이름
        return True
    nxt = re.match(r"\s*([가-힣]+)", after)
    if not nxt:
        return False
    word = _strip_josa(nxt.group(1))
    if word.endswith(NAME_SUFFIX) or word.startswith(NAME_SUFFIX):
        return True
    # '글로벌 세이프 캠퍼스 프로그램'처럼 조사 없이 이어진 명사 묶음 끝(3어절 안)이 행사·사업 이름 꼬리면 이름 안으로 봄
    if not re.match(r"\s", text[e:e + 1]):
        return False
    toks = re.findall(r"[가-힣]+|[^\s가-힣]+", after)[:4]
    for tok in toks:
        if not re.fullmatch(r"[가-힣]+", tok):
            return False
        if tok.endswith(NAME_SUFFIX) or _strip_josa(tok).endswith(NAME_SUFFIX):
            return True
        if not _bare_noun(tok):
            return False
    return False


@lru_cache(maxsize=1)
def stdict_headwords() -> dict:
    """표준국어대사전 표제어 여부(collect_stdict_headwords.py 결과). 파일이 없으면 빈 사전."""
    path = os.path.join(os.path.dirname(DATA), "stdict_headwords.json")
    return json.load(open(path, encoding="utf-8")) if os.path.exists(path) else {}


def check_words(text: str, strict: bool = False) -> list[Finding]:
    entries = load_dict()["entries"]
    starts = _line_index(text)
    out: list[Finding] = []
    toks = [(m.group(0), m.start(), m.end()) for m in RE_EOJEOL.finditer(text)]
    seen_no: set[int] = set()
    i = 0
    while i < len(toks):
        hit = None
        # 띄어 쓴 두세 어절이 한 항목일 수 있음(예: '레이트 체크')
        for n in (3, 2, 1):
            if i + n > len(toks):
                continue
            seg = toks[i:i + n]
            if n > 1 and any(text[seg[k][2]:seg[k + 1][1]].strip() for k in range(n - 1)):
                continue  # 어절 사이에 공백 말고 다른 글자가 있으면 이어 보지 않음
            if n > 1 and seg[0][1] > 0 and text[seg[0][1] - 1].isdigit():
                continue  # '10시 소등'의 '시'처럼 숫자에 붙은 단위는 다음 어절과 이어 보지 않음('시소' 오탐)
            joined = "".join(t[0] for t in seg)
            for cand in (joined, _strip_josa(joined)):
                e = entries.get(cand)
                if e and e["grade"] in ("high", "medium") and cand not in ACCEPTED_LOANWORDS \
                        and cand not in NATIVE_HOMOGRAPHS and cand not in SENSE_DROP:
                    hit = (e, seg[0][1], seg[-1][2] - (len(joined) - len(cand)), n)
                    break
            if hit:
                break
        if hit:
            e, s, t_end, n = hit
            if e["no"] not in seen_no:  # 같은 말은 처음 나온 곳 한 번만 지적
                seen_no.add(e["no"])
                short = len(e["surface"].replace(" ", "")) <= 2
                named = _name_context(text, s, t_end)
                settled = bool(stdict_headwords().get(e["surface"].replace(" ", ""))) and not strict
                conf = MID if (e["grade"] == "high" and not short and e["surface"] not in SENSE_SPLIT
                               and not named and not settled) else LOW
                note = " (고유한 이름·제목 안이라 참고만)" if named else ""
                if settled:
                    note += " (표준국어대사전에 오른 굳은 외래어 — 참고, strict 모드에서 제안)"
                out.append(Finding("WORD-01", _line_of(starts, s), s, t_end, text[s:t_end], top_candidates(e["refined"]), conf,
                                   f"국립국어원 다듬은 말 {e['no']}번: '{e['surface']}' → '{e['refined']}'{note}", False))
            i += n
        else:
            i += 1
    return out


RE_LATIN = re.compile(r"(?<![A-Za-z0-9@/.:_-])([A-Za-z][A-Za-z0-9&]*(?:[-.][A-Za-z0-9&]+)*)(?![A-Za-z0-9@/_-])")
# 낱말 첫머리(공백·괄호·따옴표·쌍점 뒤)에서만 시작해 'a@a@…' 같은 긴 입력에서도 선형 시간으로 끝나게 한다.
RE_URLMAIL = re.compile(r"(?<![^\s(\[<\"'“‘「:：])(?:https?://\S+|www\.\S+|[^\s@()<>\[\]]+@[^\s@]+\.[^\s@]+)")


SHORT_LOWER_MAX = 3
RE_LOWER_WORD = re.compile(r"\b[a-z]{2,}\b")


def _english_line(text: str, pos: int) -> bool:
    """한글이 없고 소문자 영어 낱말이 2개 이상인 줄 = 영어 문장."""
    s = text.rfind("\n", 0, pos) + 1
    e = text.find("\n", pos)
    line = text[s:e if e >= 0 else len(text)]
    return not re.search(r"[가-힣]", line) and len(RE_LOWER_WORD.findall(line)) >= 2


def check_latin(text: str, strict: bool = False) -> list[Finding]:
    entries = load_dict()["entries"]
    starts = _line_index(text)
    masked = RE_URLMAIL.sub(lambda m: " " * len(m.group(0)), text)
    glossed: set[str] = set()
    gloss_pos: dict[str, int] = {}  # 처음으로 풀이가 붙은 위치
    for m in RE_LATIN.finditer(masked):
        tok = m.group(1)
        before = masked[max(0, m.start() - 14):m.start()]
        after = masked[m.end():m.end() + 4]
        # '사회관계망서비스 (SNS)', '조선협력센터 (이하 KUSPC)', 'SNS(누리 소통망)'처럼 이미 풀이가 붙은 경우
        if re.search(r"[가-힣][^()\n]{0,2}\(\s*(이하\s*)?$", before) or re.match(r"\s*\(\s*[가-힣]", after):
            glossed.add(tok.upper())
            gloss_pos.setdefault(tok.upper(), m.start())
    out: list[Finding] = []
    reported: set[str] = set()
    for m in RE_LATIN.finditer(masked):
        tok = m.group(1)
        up = tok.upper()
        if up in SAFE_LATIN or up in reported or len(tok) == 1:
            continue
        # 풀이는 처음 나온 곳에 있어야 함: 처음 나온 곳이 풀이 붙은 자리면 통과
        if up in glossed and gloss_pos[up] <= m.start():
            reported.add(up)
            continue
        late_gloss = up in glossed  # 뒤에서야 풀이가 나옴
        if re.fullmatch(r"(.)\1+", up):  # OO, XX 같은 자리 표시
            continue
        e = entries.get(up)
        base = next((v for k, v in BASE_ACRONYMS.items() if k.upper() == up), None)
        if not base and not e and re.search(r"[a-z]", tok):
            continue  # 소문자가 든 낱말(Please, the, December)은 약어가 아니라 영어 낱말: 풀이 자리표시를 만들지 않음
        if not base and tok.islower() and len(tok) <= SHORT_LOWER_MAX:
            continue  # 'at', 'pm' 같은 짧은 소문자 낱말은 영어 낱말(사전의 AT·PM 약어와 다름)
        if _english_line(masked, m.start()):
            continue  # 한글 없는 영어 문장 안의 낱말은 약어 검사에서 뺀다
        reported.add(up)  # 같은 약어는 처음 나온 곳 한 번만 지적
        nxt = masked[m.end():m.end() + 4]
        prv = masked[max(0, m.start() - 2):m.start()]
        # 상호·등급처럼 바꿀 수 없는 이름일 가능성: 바로 한글이 붙음(SK텔레콤), 금융사 이름, 등급 표기(A·AA·AAA)
        proper = bool(re.match(r"\s?(텔레콤|이앤씨|증권|은행|생명|보험|연금|그룹|현대|카드|금융|전자|화학)", nxt)) \
            or (bool(re.match(r"[가-힣]", nxt)) and not re.match(r"(을|를|이|가|은|는|의|에|와|과|로|으로|도|만|등)", nxt)) \
            or "·" in prv + nxt[:1] or bool(re.fullmatch(r"A{1,3}|B{1,3}|C{1,3}", up)) \
            or bool(re.match(r"[가-힣]", masked[m.start() - 1:m.start()]))  # '위기소통TF'처럼 한글 이름에 붙은 약어
        english_phrase = bool(re.search(r"[A-Za-z]\s?$", masked[max(0, m.start() - 2):m.start()])) \
            or bool(re.match(r"^\.?\s?[A-Za-z]", masked[m.end():m.end() + 3]))
        if base:
            sugg, src, conf = f"{base}({tok})", "이 도구 기본 약어표", HIGH
            if up in COMMON_ACRONYMS and not strict:
                conf = LOW  # 널리 쓰는 약어: 참고로만
                src += " — 널리 쓰는 약어라 참고"
        elif e:
            # 사전의 로마자 항목은 뜻이 갈리는 경우가 많아(SSG, DR 등) 참고로만 — 검증 표본 결과
            sugg, src, conf = f"{top_candidates(e['refined'])}({tok})", f"국립국어원 다듬은 말 {e['no']}번(뜻 확인 필요)", LOW
        else:
            # 풀이를 모르는 약어는 고유명사(기관·회사·지명)일 때가 많아 '낮음'(제안)으로만 둔다
            # (보도자료 20건 손 검수: 풀이 모르는 약어 지적 중 다수가 외국 기관·상호, 2026-12-01).
            sugg, src, conf = "", "이 도구가 풀이를 몰라 고칠 말은 비워 둠 — 한글 풀이를 직접 적어 주세요", LOW
        if proper or english_phrase or _name_context(masked, m.start(), m.end()):
            conf = LOW  # 상호·등급·영문 구절·기관 이름 안일 수 있어 참고로만
            src += " — 상호·기관 이름·영문 구절 안일 수 있어 참고"
        if late_gloss:
            src += ", 뒤에 풀이가 있으나 처음 나온 곳에는 없음"
        out.append(Finding("LATIN-01", _line_of(starts, m.start()), m.start(), m.end(), tok, sugg, conf,
                           f"로마자 '{tok}'를 한글 풀이 없이 썼습니다. 처음 나올 때 한글로 쓰고 괄호에 원어를 적습니다({src}).",
                           False))
    return out
