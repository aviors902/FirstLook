FROM python:3.11-slim

# Set a working directory
WORKDIR /app

# Keep Python output unbuffered (helpful for logs)
ENV PYTHONUNBUFFERED=1

# Install system dependencies needed to build wheels and handle images
RUN apt-get update \
	&& apt-get install -y --no-install-recommends \
	   build-essential \
	   libffi-dev \
	   libjpeg-dev \
	   zlib1g-dev \
	   libpng-dev \
	   ca-certificates \
	&& rm -rf /var/lib/apt/lists/*

# Copy only the requirements first for better caching
COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

# Copy application code (files excluded by .dockerignore will not be copied)
COPY . /app

# Create data directories (uploads, data, static/wallpapers)
RUN mkdir -p /app/uploads /app/data /app/static/wallpapers \
	&& chmod -R a+rwX /app/data /app/uploads /app/static/wallpapers

# Default environment variables (can be overridden at runtime)
ENV GROOM_NAME="Alex"
ENV BRIDE_NAME="Madeleine"
ENV ADMIN_USERNAME="admin"
ENV ADMIN_PASSWORD="password"
ENV DATA_DIR="/app/data"

# Expose port used by Hypercorn
EXPOSE 8000

# Start entrypoint (it will chown mounts) then run the server
CMD ["gunicorn", "-w", "1", "-b", "0.0.0.0:8000", "app:app"]
