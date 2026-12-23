FROM mmb-l1-electrolyte-chem:v1
USER root
COPY . /tests/
RUN chmod +x /tests/test.sh && chmod 700 /tests
WORKDIR /tests
