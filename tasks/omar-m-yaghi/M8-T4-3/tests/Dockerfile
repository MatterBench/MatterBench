FROM mmb-l1-electrolyte-chem:v1
USER root
COPY . /tests/
RUN chmod +x /tests/test.sh
RUN chmod 700 /tests && chmod -R a+rX /tests/papers
WORKDIR /tests
