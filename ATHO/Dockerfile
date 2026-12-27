FROM ubuntu:20.04
RUN apt-get -o Acquire::Retries=4 update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    build-essential ca-certificates openssl pkg-config python3 binutils opencl-headers ocl-icd-opencl-dev \
    && rm -rf /var/lib/apt/lists/*
ENV PATH="/rust/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
