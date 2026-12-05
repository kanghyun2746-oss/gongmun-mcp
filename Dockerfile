# 공문 통역사 MCP 서버 — Be My Agent Builder 'Git 소스 빌드'용
# Streamable HTTP, 경로 /mcp, 포트 8000(빌더 기본값; 8080 금지). 외부 API·키 없음.
FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONIOENCODING=utf-8 HOST=0.0.0.0
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY server.py .
COPY gongmun ./gongmun
RUN useradd -r -u 10001 app && chown -R app /app
USER app
EXPOSE 8000
CMD ["python", "server.py"]
