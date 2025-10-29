FROM python:3.11-slim

WORKDIR /app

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

# Ensure uploads folder exists
RUN mkdir -p uploads

# Expose Flask port
EXPOSE 5000

# Run Flask directly
CMD ["python", "app.py"]
