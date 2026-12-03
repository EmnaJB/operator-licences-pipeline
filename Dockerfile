FROM python:3.12-slim

WORKDIR /app

# Dependencies first: this layer is cached until requirements.txt changes
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY pipeline/ pipeline/

# Do not run as root
RUN useradd --create-home appuser
USER appuser

# All configuration comes from environment variables (see .env.example)
CMD ["python", "-m", "pipeline.main"]
