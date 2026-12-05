# 공문 통역사 MCP 서버

공문서·보도자료를 법정 서식 규칙과 국립국어원 '다듬은 말'로 검수하는 MCP 서버입니다.

- 전송 방식: Streamable HTTP, 경로 `/mcp`, 포트 8000(환경 변수 `PORT`로 변경)
- 외부 API 호출·API 키 없음(사전·규칙 내장), 입력 문서를 저장하지 않음
- 실행: `pip install -r requirements.txt && python server.py`
- 시험: `pip install pytest && python -m pytest -q tests`

사전 출처: 국립국어원 '다듬은 말', 표준국어대사전 표제어 여부(2026-12-01~02 조회).
