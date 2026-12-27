FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
RUN groupadd --system rescue && useradd --system --gid rescue rescue && mkdir -p /data && chown rescue:rescue /data
COPY agent.py copybook.py server.py service.py tms.py ./
COPY web ./web
ENV DB_PATH=/data/rescue.sqlite PORT=8000
USER rescue
EXPOSE 8000
CMD ["python", "server.py"]
