FROM python:3.14-slim

WORKDIR /app
RUN python -m pip install --no-cache-dir 'python-tds>=1.17,<2'
COPY init/bootstrap.py /app/bootstrap.py
ENTRYPOINT ["python", "/app/bootstrap.py"]
