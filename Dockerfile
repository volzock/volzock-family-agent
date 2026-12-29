FROM python:3.12-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends bash nodejs npm ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
COPY infrastructure/migrations ./infrastructure/migrations
RUN pip install --no-cache-dir .

RUN useradd --create-home --uid 10001 agent && mkdir /app/workspaces && chown agent /app/workspaces
USER agent
ENV FAMILY_AGENT_ROOT=/app
EXPOSE 8000
CMD ["family-agent"]
