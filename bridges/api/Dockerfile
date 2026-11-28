# The core in a box: one container per call, mounting only that tester's sandbox at /sandbox (bridges/api).
#   docker build -f bridges/api/Dockerfile -t silo-core:$(cat core/VERSION) .
FROM python:3.12-slim
COPY core/requirements.txt /opt/silo/core/requirements.txt
RUN pip install --no-cache-dir -r /opt/silo/core/requirements.txt
COPY core/VERSION /opt/silo/core/VERSION
COPY core/lib /opt/silo/core/lib
WORKDIR /opt/silo/core
ENV PYTHONDONTWRITEBYTECODE=1 IDLI_SANDBOX=/sandbox
ENTRYPOINT ["python", "-m", "lib.idlicli"]
