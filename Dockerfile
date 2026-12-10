FROM debian:bookworm-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    python3 \
    python3-pip \
    python3-geopandas \
    python3-pandas \
    python3-shapely \
    python3-pyproj \
    python3-sklearn \
    python3-pil \
    fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

RUN pip3 install --no-cache-dir --break-system-packages \
    fastapi \
    uvicorn \
    requests \
    polyline \
    fpdf2 \
    staticmap \
    "sqlalchemy<2" \
    psycopg2-binary \
    geoalchemy2

COPY . .

EXPOSE 8000

CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000"]