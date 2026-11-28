FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .

# Domyślnie generuje mapę atrakcji; uruchom main2.py, aby stworzyć plan podróży
CMD ["python", "main.py"]
