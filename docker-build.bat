@echo off

echo Building Cosmali Docker image...

if not exist "cert.pem" (
    echo SSL certificates not found. Generating self-signed certificates...
    python src\generate_certificates.py --certfile cert.pem --keyfile key.pem
) else if not exist "key.pem" (
    echo SSL certificates not found. Generating self-signed certificates...
    python src\generate_certificates.py --certfile cert.pem --keyfile key.pem
)

docker build -t cosmali:latest .

echo Build completed successfully!
echo To run the container:
echo   docker-compose up -d
echo.
echo Or run directly:
echo   docker run -d -p 5000:5000 -v "%cd%/users.db:/app/users.db" cosmali:latest
