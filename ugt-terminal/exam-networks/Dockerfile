# Exam projects (Network Analysis, Social Media and Web Analytics): network models in R (igraph)
# and collectors in Python (standard library and numpy). Reads the UGT API and public sources,
# writes only to the volume mounted at /data. No ports, no secrets.
FROM r-base:4.6.2
RUN apt-get update && apt-get install -y --no-install-recommends \
        python3 python3-numpy ca-certificates tzdata gzip \
        r-cran-igraph r-cran-data.table r-cran-jsonlite \
    && rm -rf /var/lib/apt/lists/*
# /data is the volume of the service. /input is the volume written by the API with the values typed
# in the UGT page (read-only here): it is left writable in the image so that the API can write to
# the volume whichever container creates it first.
RUN useradd -m -u 1002 xn && mkdir -p /data /input && chown xn:xn /data && chmod 1777 /input
WORKDIR /app
COPY xn/ xn/
COPY r/ r/
COPY results/ results/
COPY tests/ tests/
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 TZ=UTC LC_ALL=C.UTF-8
# an image that does not pass its own tests is never started
RUN XN_DATA=/tmp/xn-test XN_INPUT=/tmp/xn-test python3 -m unittest discover -s tests -t . \
    && for f in tests/test_*.R; do Rscript "$f" || exit 1; done && rm -rf /tmp/xn-test
USER xn
CMD ["python3", "-m", "xn.runner"]
