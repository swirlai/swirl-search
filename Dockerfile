FROM python:3.14.11-slim-trixie

# Build profile (TECH_DESIGN_swirl_for_backstage.md section 3.8).
#   full      - the default image, unchanged: en_core_web_lg, every extra
#   backstage - the SWIRL for Backstage image: one small spaCy model, Presidio
#               pointed at that same model, Redis started inside the container
#               by docker/backstage/entrypoint.sh
# Build with: docker build --build-arg SWIRL_PROFILE=backstage .
ARG SWIRL_PROFILE=full
ENV SWIRL_PROFILE=${SWIRL_PROFILE}

# Runtime packages only, in a single RUN to reduce layers:
#   jq           - docker-compose.yaml writes the Galaxy config with it
#   procps       - swirl.py checks service PIDs with `ps`
#   redis-server - the backstage profile runs Redis inside the container
# No compiler toolchain (build-essential, python3-dev, libpq-dev): every compiled
# dependency installs from a wheel on amd64 and arm64, psycopg2-binary carries its
# own libpq, and the one sdist (func_timeout) is pure Python. If a dependency ever
# ships without a wheel, the pip step below fails instead of compiling silently.
# Debian packages come from the base tag as it ships. If the base lags a fix, add a
# verified `apt-get install -y --only-upgrade <package>` step below and drop it once
# the base tag carries the fix.
# One exception today: passwd, for CVE-2026-150246. Debian fixed it in
# 1:4.17.5-0+deb13u1; the 3.14.11 base tag still ships 1:4.17.4-2 (checked 2026-12-18).
RUN apt-get update && apt-get install -y \
    jq \
    procps \
    redis-server \
&& apt-get install -y --no-install-recommends --only-upgrade passwd \
&& apt-get clean \
&& rm -rf /var/lib/apt/lists/*

# Copy application files (see .dockerignore for list of exclusions)
COPY . /app
COPY ./db.sqlite3.dist /app/db.sqlite3
COPY ./.env.docker /app/.env
COPY ./download-nltk-resources.sh /app/

# Near the top or just before WORKDIR
ENV BLIS_ARCH=generic

WORKDIR /app

# Optimize pip and Python installations; install spaCy version matching requirements.txt
RUN pip install --no-cache-dir --upgrade pip setuptools wheel && \
    SPACY_VERSION=$(grep -E '^[sS]pacy(==|>=)' requirements.txt | head -1 | sed -E 's/^[sS]pacy(==|>=)//') && \
    if [ -n "$SPACY_VERSION" ]; then \
      echo "Found spaCy version $SPACY_VERSION in requirements.txt"; \
      pip install --no-cache-dir --only-binary :all: spacy==$SPACY_VERSION || \
      pip install --no-cache-dir spacy==$SPACY_VERSION; \
    else \
      echo "No pinned spaCy version found in requirements.txt, installing latest spaCy wheel"; \
      pip install --no-cache-dir --only-binary :all: spacy || \
      pip install --no-cache-dir spacy; \
    fi && \
    pip install --no-cache-dir -r requirements.txt && \
    pip install --no-cache-dir --upgrade grpcio

# Swirl install requirements.
#
# The backstage profile installs en_core_web_sm instead of en_core_web_lg and
# repoints Presidio's default NLP configuration at it, because
# swirl/processors/remove_pii.py builds an AnalyzerEngine at import time and
# Presidio's stock conf names en_core_web_lg, which would then be missing.
# SWIRL_SPACY_MODEL_EN makes swirl/spacy.py use the same model.
RUN if [ "$SWIRL_PROFILE" = "backstage" ]; then \
      python -m spacy download en_core_web_sm && \
      PRESIDIO_CONF="$(python -c 'import os, presidio_analyzer; print(os.path.dirname(presidio_analyzer.__file__))')/conf/default.yaml" && \
      sed -i 's/en_core_web_lg/en_core_web_sm/' "$PRESIDIO_CONF" && \
      echo "backstage profile: spaCy en_core_web_sm, Presidio repointed in $PRESIDIO_CONF"; \
    else \
      python -m spacy download en_core_web_lg; \
    fi && \
    ./download-nltk-resources.sh

# The backstage profile ships its own environment defaults and runs Redis,
# Django and Celery in one container against a /data volume.
RUN if [ "$SWIRL_PROFILE" = "backstage" ]; then \
      cp /app/.env.backstage.dist /app/.env && \
      chmod +x /app/docker/backstage/entrypoint.sh; \
    fi

# Install the Galaxy UI
COPY --from=swirlai/spyglass:latest /usr/src/spyglass/ui/dist/spyglass/browser/. /app/swirl/static/galaxy
COPY --from=swirlai/spyglass:latest /usr/src/spyglass/ui/config-swirl-demo.db.json /app/

EXPOSE 8000

# The health endpoint is AllowAny and returns 503 until Redis, the Celery
# worker and the Tantivy reader are all up (TECH_DESIGN section 3.7).
# docker/healthcheck.py asks /swirl/sapi/health/backstage/ under a host name
# the deployment allows.
HEALTHCHECK --interval=5s --timeout=5s --start-period=10s --retries=18 \
    CMD python /app/docker/healthcheck.py

# The default image is always started with an explicit command (see
# docker-compose.yaml), which overrides this. The backstage image relies on it.
CMD ["/app/docker/backstage/entrypoint.sh"]
