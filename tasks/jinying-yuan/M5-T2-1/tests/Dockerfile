FROM mmb-l0-base:v1
USER root
WORKDIR /tests
COPY . /tests/
RUN chmod +rx /tests/test.sh
CMD ["bash", "/tests/test.sh"]
