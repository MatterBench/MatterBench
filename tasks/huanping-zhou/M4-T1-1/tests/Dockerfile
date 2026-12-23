FROM mmb-l1-electrolyte-chem:v1
USER root
WORKDIR /tests
COPY . /tests/
RUN chmod +x /tests/test.sh
CMD ["/tests/test.sh"]
