FROM mmb-l0-base:v1
USER root
RUN id agent >/dev/null 2>&1 || useradd -m -s /bin/bash agent
WORKDIR /workspace
COPY data/ /workspace/data/
RUN mkdir -p /workspace/submission /workspace/work && \
    chown root:root /workspace && chmod 755 /workspace && \
    chmod -R a+rX,go-w /workspace/data && \
    chown agent /workspace/submission /workspace/work && \
    chmod 755 /workspace/submission /workspace/work
ENV DATA_DIR=/workspace/data AUDIT_DIR=/workspace/submission
USER agent
WORKDIR /workspace
