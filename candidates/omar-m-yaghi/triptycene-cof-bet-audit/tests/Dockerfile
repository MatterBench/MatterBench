FROM mmb-l0-base:v1
USER root
COPY . /tests/
RUN chmod +x /tests/test.sh && chmod 700 /tests
WORKDIR /tests
ENTRYPOINT []
CMD ["bash", "/tests/test.sh"]
