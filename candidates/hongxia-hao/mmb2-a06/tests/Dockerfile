FROM mmb-l1-electrolyte-chem:v1
USER root
WORKDIR /tests
COPY . /tests/
RUN chmod +x /tests/test.sh
ENTRYPOINT []
CMD ["bash", "/tests/test.sh"]
