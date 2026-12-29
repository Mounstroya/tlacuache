# 1) Panel
FROM node:22-alpine AS panel
WORKDIR /panel
COPY panel/package.json panel/package-lock.json ./
RUN nice -n 19 npm ci --no-audit --no-fund --ignore-scripts
COPY panel/ ./
COPY textos/ /textos/
RUN nice -n 19 npm run build

# 2) Servidor
FROM python:3.12-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /srv
COPY requirements.txt ./
RUN nice -n 19 pip install -r requirements.txt \
 && useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin app \
 && mkdir /datos && chown 10001:10001 /datos && chmod 700 /datos
COPY app/ ./app/
COPY textos/ ./textos/

# 3) Pruebas: docker build --target pruebas
FROM base AS pruebas
COPY requirements-pruebas.txt ./
RUN nice -n 19 pip install -r requirements-pruebas.txt
COPY generar_semilla.py ./
COPY pruebas/ ./pruebas/
USER 10001:10001
CMD ["python", "-m", "pytest", "-q", "-p", "no:cacheprovider", "pruebas"]

# 4) Imagen final
FROM base AS final
COPY --from=panel /panel/dist ./panel/
USER 10001:10001
VOLUME /datos
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/salud', timeout=4)"]
CMD ["python", "-m", "app"]
