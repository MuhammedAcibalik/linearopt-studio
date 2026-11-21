FROM python:3.11.17-slim@sha256:b95327ce1439e687237841b0210677aeadd62d55a060a5f6bcb9c15bf6251dd3 AS runtime

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHON_DOTENV_DISABLED=1 \
    OPENBLAS_NUM_THREADS=1 \
    OMP_NUM_THREADS=1 \
    MKL_NUM_THREADS=1 \
    NUMEXPR_NUM_THREADS=1

WORKDIR /app
COPY requirements.txt .
RUN python -m pip install --disable-pip-version-check --no-cache-dir --only-binary=:all: -r requirements.txt \
    && python -m pip check

COPY *.py .
COPY optimization/ ./optimization/
COPY routes/ ./routes/

USER 10001:10001

FROM runtime AS worker
ENV LINEAROPT_MANAGED_ROLE=worker LINEAROPT_EXECUTION_MODE=cgroup
CMD ["python", "-m", "worker"]

FROM worker AS managed-attempt
ENTRYPOINT ["python", "-m", "managed_attempt"]
CMD []

FROM runtime AS api
ENV LINEAROPT_MANAGED_ROLE=api WORKER_ENABLED=false REQUIRE_ADMIN_MFA=true
EXPOSE 8080
CMD ["python", "-m", "uvicorn", "server:app", "--host", "0.0.0.0", "--port", "8080", "--no-access-log", "--no-proxy-headers"]
