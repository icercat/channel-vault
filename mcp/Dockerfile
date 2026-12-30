FROM python:3.12-slim-bookworm
WORKDIR /srv
RUN pip install --no-cache-dir mcp==2.4.1
COPY store.py server.py /srv/
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
EXPOSE 8081
CMD ["python","-u","server.py"]
