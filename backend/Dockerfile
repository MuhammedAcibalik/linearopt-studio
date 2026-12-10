FROM python:3.11.17-slim@sha256:b95327ce1439e687237841b0210677aeadd62d55a060a5f6bcb9c15bf6251dd3 AS runtime

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHON_DOTENV_DISABLED=1 \
    OPENBLAS_NUM_THREADS=1 \
    OMP_NUM_THREADS=1 \
    MKL_NUM_THREADS=1 \
    NUMEXPR_NUM_THREADS=1

# Apply Debian fixes from an immutable, signed snapshot before installing wheels.
# The validity interval is disabled only for the dated snapshot sources.
RUN set -eu; \
    printf '%s\n' \
        'deb [check-valid-until=no signed-by=/usr/share/keyrings/debian-archive-keyring.gpg] https://snapshot.debian.org/archive/debian/20261201T160000Z/ trixie main' \
        'deb [check-valid-until=no signed-by=/usr/share/keyrings/debian-archive-keyring.gpg] https://snapshot.debian.org/archive/debian-security/20261204T160000Z/ trixie-security main' \
        'deb [check-valid-until=no signed-by=/usr/share/keyrings/debian-archive-keyring.gpg] https://snapshot.debian.org/archive/debian-security/20261210T160000Z/ trixie-security main' \
        > /tmp/linearopt-security.list; \
    set -- -o Acquire::Retries=0 -o Acquire::https::Timeout=30 \
        -o Dir::Etc::sourcelist=/tmp/linearopt-security.list -o Dir::Etc::sourceparts=-; \
    apt-get "$@" update; \
    apt-get "$@" --yes --no-install-recommends --only-upgrade install \
        'apt=3.0.4' 'libapt-pkg7.0=3.0.4' \
        'libc-bin=2.41-12+deb13u6' 'libc6=2.41-12+deb13u6' \
        'libzstd1=1.5.7+dfsg-1+deb13u1' 'zlib1g=1:1.3.dfsg+really1.3.1-1+deb13u1' \
        'libssl3t64=3.5.10-1~deb13u1' 'openssl=3.5.10-1~deb13u1' \
        'openssl-provider-legacy=3.5.10-1~deb13u1'; \
    rm -f /tmp/linearopt-security.list; \
    rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
# Dependency installation is a build step. Keep package installers and their
# vendored archive tools out of all three runnable images.
RUN python -m pip install --disable-pip-version-check --no-cache-dir --only-binary=:all: -r requirements.txt \
    && python -m pip check \
    && python -m pip uninstall --yes setuptools wheel pip \
    && rm -rf /usr/local/lib/python3.11/ensurepip/_bundled

COPY *.py .
COPY optimization/ ./optimization/
COPY routes/ ./routes/

# The service account only runs Python. Keep package inventory intact while
# removing privilege transitions and restricting unused system utilities.
RUN find /usr /bin /sbin -xdev -type f -perm /6000 -exec chmod a-s {} + \
    && chmod 0700 /usr/bin/infocmp /usr/bin/mount /usr/bin/umount /usr/bin/nsenter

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
