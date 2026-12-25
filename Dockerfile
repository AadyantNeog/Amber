# Rebuilds the results tables from stored records. It holds no browser and starts no apps.
FROM python:3.13-slim@sha256:8ecf205d1da0963036b80808e1d91b2a92c6eb305ecf9e663b5b4934e33d0f1f
WORKDIR /amber
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN pip install --no-cache-dir --disable-pip-version-check -r requirements.txt
COPY amber amber
COPY judge judge
COPY bench bench
COPY workflows workflows
COPY results results
USER nobody
ENTRYPOINT ["python", "-m", "bench"]
CMD ["reproduce"]
