# Only the package acquisition stage gets network access. Rebuild with the pinned SDK.
ARG SDK
FROM ${SDK} AS packages
RUN sed -i 's|http://ports.ubuntu.com|https://ports.ubuntu.com|g' /etc/apt/sources.list.d/ubuntu.sources && \
    mkdir /download && apt-get update && apt-get -o Dir::Cache::archives=/download -y --download-only --no-install-recommends install \
    ripgrep unzip python3 python-is-python3 postgresql-client-16 jq
FROM ${SDK}
RUN --mount=type=bind,from=packages,source=/download,target=/debs \
    --mount=type=bind,source=ubuntu-arm64.sha256,target=/checksums \
    --network=none cd /debs && sha256sum -c /checksums && \
    DEBIAN_FRONTEND=noninteractive apt-get -y install $(awk '{print "/debs/" $2}' /checksums)
