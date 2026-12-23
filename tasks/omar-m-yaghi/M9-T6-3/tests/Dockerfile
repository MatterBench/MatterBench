FROM mmb-l0-base:v1
USER root
COPY . /tests/
RUN chmod +x /tests/test.sh
RUN chmod 700 /tests && chmod 600 /tests/gold.json
WORKDIR /tests
ENTRYPOINT []
CMD ["bash", "/tests/test.sh"]
