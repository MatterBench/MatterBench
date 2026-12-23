FROM mmb-l1-electrolyte-chem:v1
USER root
COPY . /tests/
RUN chmod +x /tests/test.sh
WORKDIR /tests
CMD ["/tests/test.sh"]
