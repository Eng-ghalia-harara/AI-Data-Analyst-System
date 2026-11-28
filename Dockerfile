# Use official lightweight Python image
FROM python:3.12-slim AS base

# Set non‑interactive mode for apt
ENV DEBIAN_FRONTEND=noninteractive

# Install system dependencies needed by pandas, plotly, etc.
RUN apt-get update && \
    apt-get install -y --no-install-recommends \
        build-essential \
        gcc \
        libatlas-base-dev \
        libglib2.0-0 \
        libsm6 \
        libxext6 \
        libxrender-dev && \
    rm -rf /var/lib/apt/lists/*

# Create a non‑root user for security
RUN useradd -m appuser && \
    mkdir /app && chown appuser:appuser /app
USER appuser
WORKDIR /app

# Copy only requirements first for layer caching
COPY --chown=appuser:appuser requirements.txt .
RUN pip install --no-cache-dir -U pip && \
    pip install --no-cache-dir -r requirements.txt

# Copy the application source code
COPY --chown=appuser:appuser . .

# Expose Streamlit default port
EXPOSE 8501

# Use Streamlit's built‑in server (you can switch to gunicorn if needed)
CMD ["streamlit", "run", "src/app/app.py", "--server.port=8501", "--server.headless=true", "--server.maxUploadSize=100", "--theme.base=dark", "--theme.primaryColor=#F97316", "--theme.backgroundColor=#0B1220", "--theme.secondaryBackgroundColor=#111C30", "--theme.textColor=#F8FAFC"]
