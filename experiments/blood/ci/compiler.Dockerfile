ARG RUNTIME_IMAGE
FROM ${RUNTIME_IMAGE}
COPY toolchain /toolchain
COPY project /project
WORKDIR /project
