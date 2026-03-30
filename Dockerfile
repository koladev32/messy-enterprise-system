FROM python:3.9-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

EXPOSE 5001 5002 5003 5004 5005

CMD ["python", "-u", "auth-service/app.py"]
