# The test container. Built only by "make setup".
# TARGETARCH picks the CPython build; only that stage is downloaded.

FROM scratch AS cpython-arm64
ADD --checksum=sha256:5c8db1c21023316adad827a46d917bbbd6a85ae4e39bc3a58febda712c2f963d \
    https://github.com/astral-sh/python-build-standalone/releases/download/20260414/cpython-3.14.4%2B20260414-aarch64-unknown-linux-gnu-install_only.tar.gz /cpython.tar.gz

FROM scratch AS cpython-amd64
ADD --checksum=sha256:e17275eaf95ceb5877aa6816e209b7733f41fee401d39c3921b88fb73fc4a4ba \
    https://github.com/astral-sh/python-build-standalone/releases/download/20260414/cpython-3.14.4%2B20260414-x86_64-unknown-linux-gnu-install_only.tar.gz /cpython.tar.gz

FROM cpython-${TARGETARCH} AS cpython

# The digest is the multi-platform index for playwright:v1.66.0-noble.
FROM mcr.microsoft.com/playwright:v1.66.0-noble@sha256:34fd38488e4367bb217f88795119f8f07eb2822ee8684d7f24d3430945319bbe
RUN --mount=type=bind,from=cpython,source=/cpython.tar.gz,target=/tmp/cpython.tar.gz \
    tar -xzf /tmp/cpython.tar.gz -C /opt
ENV PATH=/work/node_modules/.bin:/opt/python/bin:$PATH \
    PIP_DISABLE_PIP_VERSION_CHECK=1 NEXT_TELEMETRY_DISABLED=1 NPM_CONFIG_UPDATE_NOTIFIER=false

# Both lock files are installed together, so the API's versions cannot drift.
COPY app/api/requirements.lock /tmp/api.lock
COPY tests/environment/requirements.lock /tmp/tests.lock
RUN python3 -m pip install --no-cache-dir --require-hashes --only-binary=:all: \
    -r /tmp/api.lock -r /tmp/tests.lock

# Packages for the tests themselves.
WORKDIR /work
COPY tests/environment/package.json tests/environment/package-lock.json ./
RUN npm ci --no-audit --no-fund

# The console's packages, so that tsc can check app/web. The source is mounted later.
WORKDIR /work/app
COPY app/web/package.json app/web/package-lock.json ./
RUN npm ci --no-audit --no-fund

WORKDIR /work
