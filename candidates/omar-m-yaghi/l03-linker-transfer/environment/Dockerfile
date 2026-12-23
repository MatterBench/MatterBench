FROM mmb-l0-base:v1
USER root
WORKDIR /workspace
COPY data/ /workspace/data/
COPY tools/ /workspace/tools/
RUN mkdir -p submission && chown agent submission
USER agent
CMD ["bash"]
