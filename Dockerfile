# Use Python 3.11 slim image as base
FROM python:3.11-slim

# Set working directory
WORKDIR /app

# Set environment variables
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app

# Install system dependencies
RUN apt-get update && apt-get install -y \
    gcc \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements first to leverage Docker cache
COPY requirements.txt .

# Install Python dependencies
RUN pip install --no-cache-dir -r requirements.txt

# Copy project files
COPY src/ ./src/
COPY payload/ ./payload/
COPY *.py ./
COPY *.sh ./
COPY *.bat ./
COPY docker-start.sh ./

# Create necessary directories
RUN mkdir -p logs

# Copy SSL certificates if they exist, otherwise they'll be generated
COPY cert.pem* ./
COPY key.pem* ./

# Make startup script executable
RUN chmod +x docker-start.sh

# Create a non-root user for security
RUN useradd --create-home --shell /bin/bash app && \
    chown -R app:app /app
USER app

# Set working directory back to app root
WORKDIR /app

# Expose the application port
EXPOSE 5000

# Default command to run the application
CMD ["./docker-start.sh"]
