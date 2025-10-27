#!/bin/bash


set -e

echo "Building Cosmali Docker image..."

if [ ! -f "cert.pem" ] || [ ! -f "key.pem" ]; then
    echo "SSL certificates not found. Generating self-signed certificates..."
    python src/generate_certificates.py --certfile cert.pem --keyfile key.pem
fi

docker build -t cosmali:latest .

echo "Build completed successfully!"
echo "To run the container:"
echo "  docker-compose up -d"
echo ""
echo "Or run directly:"
echo "  docker run -d -p 5000:5000 -v \$(pwd)/users.db:/app/users.db cosmali:latest"
