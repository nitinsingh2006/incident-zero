FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY pyproject.toml .
COPY src/ src/
COPY demo_service/ demo_service/

ENV PYTHONPATH="/app/src:/app"
ENV MOCK_MODE="true"

EXPOSE 8000

CMD ["uvicorn", "incident_zero.main:app", "--host", "0.0.0.0", "--port", "8000"]
