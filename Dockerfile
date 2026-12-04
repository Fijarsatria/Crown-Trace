FROM debian:bookworm-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PATH="/opt/venv/bin:${PATH}" \
    PORT=8080

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates python3-venv python3-gdal \
    && rm -rf /var/lib/apt/lists/* \
    && /usr/bin/python3 -m venv --system-site-packages /opt/venv \
    && python -m pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu \
    && useradd --system --create-home --uid 10001 crowntrace \
    && install -d -o crowntrace /var/lib/crowntrace

WORKDIR /app
COPY Sistem/requirements.txt .
RUN python -m pip install --no-cache-dir -r requirements.txt 'numpy<2' 'shapely>=2,<3' \
    && python -c "from osgeo import gdal_array; from shapely import STRtree"
COPY Sistem/ .

USER crowntrace
EXPOSE 8080
CMD ["sh", "-c", "exec python -m crowntrace.server --hosted --host 0.0.0.0 --port \"$PORT\" --store /var/lib/crowntrace"]
