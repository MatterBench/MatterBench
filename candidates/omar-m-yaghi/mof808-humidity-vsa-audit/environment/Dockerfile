FROM mmb-l0-base:v1
USER root
WORKDIR /workspace
COPY data/ /workspace/data/
RUN mkdir -p submission work && chown agent submission work
USER agent
CMD ["bash"]
