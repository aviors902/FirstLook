# Use an official Python image
FROM python:3.12-slim

# Set working directory
WORKDIR /app

# Copy requirements.txt and install dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && \
    mkdir -p /data/uploads

# Copy the rest of the app
COPY . .

# Expose the port
EXPOSE 8000

# Command to run the app with Hypercorn
CMD ["hypercorn", "app:app", "--bind", "0.0.0.0:8000", "--workers", "4"]
