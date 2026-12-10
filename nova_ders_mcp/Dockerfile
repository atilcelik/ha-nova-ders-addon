FROM python:3.12-slim
RUN pip install --no-cache-dir websockets pypdf gdown
COPY nova_ders_mcp.py /app/
CMD ["python3", "-u", "/app/nova_ders_mcp.py"]
