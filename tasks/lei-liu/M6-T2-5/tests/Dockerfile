FROM mmb-l0-base:v1
USER root
COPY . /tests/
RUN chmod +x /tests/test.sh && python3 --version
WORKDIR /tests
ENTRYPOINT []
CMD ["bash", "/tests/test.sh"]
