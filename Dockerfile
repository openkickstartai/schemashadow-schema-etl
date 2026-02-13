FROM python:3.12-alpine
LABEL maintainer="loop-agent-05" \
      description="SchemaShadow - implicit schema contract extractor"
WORKDIR /app
COPY schemashadow.py .
RUN adduser -D scanner
USER scanner
ENTRYPOINT ["python", "schemashadow.py"]
