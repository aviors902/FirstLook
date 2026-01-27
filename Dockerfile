FROM python:3.11-slim

WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y build-essential libffi-dev && rm -rf /var/lib/apt/lists/*


# Copy dependencies and install
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy app files
COPY . .

# Set default environment variables
ENV GROOM_NAME="Alex"
ENV BRIDE_NAME="Madeleine"
ENV FLASK_ENV="production"
ENV ADMIN_USERNAME="admin"
ENV ADMIN_PASSWORD="password"

# Ensure uploads folder exists
RUN mkdir -p uploads

# Expose port 8000 (Hypercorn)
EXPOSE 8000

# Run Hypercorn in production
CMD ["hypercorn", "app:app", "--bind", "0.0.0.0:8000", "--workers", "4"]
