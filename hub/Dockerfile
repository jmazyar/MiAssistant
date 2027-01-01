FROM python:3.13-alpine
WORKDIR /app
COPY catalog.py hub.py index.html app.js ./
# /data holds keys and choices; the volume mounted there takes this owner
RUN mkdir /data && chown 1000:1000 /data
USER 1000:1000
HEALTHCHECK --interval=5s --timeout=3s --retries=6 \
  CMD python3 -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/health')"
CMD ["python3", "-u", "hub.py"]
