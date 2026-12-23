FROM mmb-l1-electrolyte-chem:v1
USER root
ENV OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
COPY . /tests/
RUN chmod +x /tests/test.sh
WORKDIR /tests
