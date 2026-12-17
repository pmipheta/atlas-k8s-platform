# syntax=docker/dockerfile:1

FROM python:3.13-slim AS build

ARG VERSION=dev
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /build
COPY requirements.txt ./
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt
COPY atlas_incident ./atlas_incident

FROM python:3.13-slim

ARG VERSION=dev
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    ATLAS_VERSION=${VERSION}

WORKDIR /app
COPY --from=build /install /usr/local
COPY --from=build /build/atlas_incident ./atlas_incident
RUN useradd --system --uid 10001 --no-create-home atlas

USER 10001
EXPOSE 8080
ENV PORT=8080

CMD ["python", "-m", "atlas_incident"]
