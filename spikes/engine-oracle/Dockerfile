FROM python:3.13.18-slim-bookworm@sha256:f0fa218d5b06f9b9235024fa061cde2cb141f726de52134471053d2d9b5324a3

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1 \
    HOME=/tmp \
    MPLCONFIGDIR=/tmp/matplotlib \
    NUMBA_CACHE_DIR=/tmp/numba

COPY requirements.txt /oracle/requirements.txt
RUN python -m pip install --require-hashes --only-binary=:all: --no-deps -r /oracle/requirements.txt

COPY oracle.py /oracle/oracle.py
USER 65534:65534
ENTRYPOINT ["python", "/oracle/oracle.py"]
