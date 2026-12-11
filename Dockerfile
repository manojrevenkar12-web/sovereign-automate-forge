FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 SAF_CONFIG=/app/configs
WORKDIR /app
COPY pyproject.toml constraints.txt ./
COPY src ./src
COPY configs ./configs
RUN pip install --no-cache-dir -c constraints.txt ".[service]" \
 && useradd --uid 10001 --gid 0 --no-create-home saf \
 && chgrp -R 0 /app && chmod -R g=u /app
# OpenShift runs containers with an arbitrary UID in group 0; nothing here needs a fixed user or a writable home.
USER 10001
ENV HOME=/tmp
EXPOSE 8080
HEALTHCHECK CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/healthz')"
CMD ["uvicorn", "saf.serve.app:app", "--host", "0.0.0.0", "--port", "8080"]
