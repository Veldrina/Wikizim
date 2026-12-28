# The software only. The archive is a file on the host, mounted at /data/wikizim.

# Keep the Python version the same as in .python-version.
FROM python:3.15-slim@sha256:0f67aa500f18586fe4e9bb124c4431661e28e5254fddab76027fc8b8fc751b8a AS python
# The base image has no bytecode for the standard library. Without it, each
# command compiles what it imports again, and takes several times as long to start.
RUN python -m compileall -q -x '/(test|idlelib|site-packages)/' \
    "$(python -c 'import sysconfig; print(sysconfig.get_path("stdlib"))')"

FROM python AS build
COPY --from=ghcr.io/astral-sh/uv:0.13.13@sha256:b22461f453ec935bce4a4c3f81f6a0b108868936a28d19ba268187a561bb27af /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_NO_CACHE=1 \
    UV_PROJECT_ENVIRONMENT=/opt/wikizim \
    UV_PYTHON=/usr/local/bin/python \
    UV_PYTHON_DOWNLOADS=never
WORKDIR /source
# The dependencies change less often than the code, so give them a layer.
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --extra server --no-install-project
COPY README.md LICENSE.md ./
COPY src src
RUN uv sync --locked --no-dev --extra server --no-editable

FROM python
COPY --from=build /opt/wikizim /opt/wikizim
ENV PATH="/opt/wikizim/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    XDG_DATA_HOME=/data
USER 10001:10001
EXPOSE 9454/tcp 9454/udp
HEALTHCHECK --interval=60s --timeout=5s --start-period=30s \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:9454/health', timeout=4)"]
ENTRYPOINT ["wiki"]
CMD ["serve", "--host", "0.0.0.0"]
