FROM python:3.12-slim

# Logi bez buforowania; pip nie zapisuje cache, żeby obraz był mniejszy
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app

# Zależności osobno, aby warstwa była cache'owana, gdy zmienia się tylko kod
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .

# Domyślnie generuje mapę atrakcji; uruchom main2.py, aby stworzyć plan podróży
CMD ["python", "main.py"]
