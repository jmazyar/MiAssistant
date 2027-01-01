FROM python:3.13-alpine
# The Docker command line and Compose, to start and stop the Ollama service of MiA
RUN apk add --no-cache docker-cli docker-cli-compose
WORKDIR /app
COPY control.py ./
HEALTHCHECK --interval=5s --timeout=3s --retries=6 \
  CMD python3 -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/health')"
CMD ["python3", "-u", "/app/control.py"]
