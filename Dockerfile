FROM python:3.13-slim

WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir .

RUN useradd --create-home app
USER app

ENV PYTHONUNBUFFERED=1
ENTRYPOINT ["tender-advisor"]
