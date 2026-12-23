FROM mmb-l0-base:v1
WORKDIR /tests
COPY . /tests/
RUN chmod +x /tests/test.sh /tests/verify.py
ENV PYTHONUTF8=1
CMD ["/tests/test.sh"]
