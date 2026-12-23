FROM mmb-l0-base:v1
USER root
RUN id agent >/dev/null 2>&1 || useradd -m -s /bin/bash agent
WORKDIR /workspace
COPY data/ /workspace/data/
RUN chown root:root /workspace && chmod 755 /workspace && chmod -R a=rX /workspace/data && mkdir -p /workspace/submission /workspace/work && chown agent /workspace/submission /workspace/work
USER agent
WORKDIR /workspace
