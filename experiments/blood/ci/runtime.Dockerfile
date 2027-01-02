# Official Ubuntu multi-architecture image index, pinned independently from Blood.
FROM ubuntu@sha256:541f4bc68ba6724c7bbf055e3f8e9fd1be134f690a5521a22e7904249ed82f09
# Trust the Ubuntu signed package archive during provisioning only.
RUN apt-get update && apt-get install -y --no-install-recommends python3 clang lld libc6-dev binutils && rm -rf /var/lib/apt/lists/*
COPY validate_binary.py /usr/local/bin/validate-blood-binary.py
