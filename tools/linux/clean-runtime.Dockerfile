FROM ubuntu:24.04

# Runtime packages only. No source checkout, compiler, development headers,
# build tree, browser or host Python environment is copied into this image.
RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
       python3 python3-yaml libstdc++6 libgcc-s1 libgfortran5 libquadmath0 \
       libfftw3-double3 libyaml-cpp0.8 libjsoncpp25 unzip \
    && rm -rf /var/lib/apt/lists/*

USER 65534:65534
ENV PATH=/usr/bin:/bin
ENTRYPOINT ["/usr/bin/python3", "-B", "/checks/smoke_clean_runtime.py"]
