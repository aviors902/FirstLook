# hypercorn_config.py

# Bind address and port
bind = "0.0.0.0:8000"

# Number of worker processes
workers = 4

# Worker class: asyncio is default, suitable for Flask
worker_class = "asyncio"

# Graceful shutdown timeout (seconds)
graceful_timeout = 30

# Keep-alive timeout for connections
keep_alive_timeout = 5

# Log configuration
accesslog = "-"  # stdout
errorlog = "-"   # stdout
loglevel = "info"

# Reload server automatically on code changes (useful for development)
# Set to True for dev, False for production
reload = False
