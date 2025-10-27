#!/bin/bash

# Docker startup script for Cosmali
set -e

# Change to src directory
cd /app/src

# Check if SSL certificates exist
if [ -f "../cert.pem" ] && [ -f "../key.pem" ]; then
    echo "SSL certificates found, starting with HTTPS..."
    exec uvicorn main:app --host 0.0.0.0 --port 5000 --ssl-certfile ../cert.pem --ssl-keyfile ../key.pem
else
    echo "SSL certificates not found, generating self-signed certificates..."
    python generate_certificates.py --certfile ../cert.pem --keyfile ../key.pem
    echo "Starting with HTTPS using generated certificates..."
    exec uvicorn main:app --host 0.0.0.0 --port 5000 --ssl-certfile ../cert.pem --ssl-keyfile ../key.pem
fi
