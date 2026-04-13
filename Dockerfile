FROM python:3.11-slim

WORKDIR /app

# Install dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy source
COPY src/ src/
COPY CLAUDE.md .

# Create directories
RUN mkdir -p data logs

# Environment
ENV PYTHONUNBUFFERED=1

CMD ["python", "-m", "src.main"]
