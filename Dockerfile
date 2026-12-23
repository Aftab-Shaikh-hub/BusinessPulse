FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt gunicorn
COPY . .
CMD gunicorn -w 1 -b 0.0.0.0:${PORT:-5000} app:app
