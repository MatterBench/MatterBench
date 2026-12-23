FROM mmb-l0-base:v1
USER root
COPY . /tests/
RUN chmod +x /tests/test.sh
RUN chmod 700 /tests && python3 -c 'import sys; assert sys.version_info[:2] == (3, 11)'
WORKDIR /tests
