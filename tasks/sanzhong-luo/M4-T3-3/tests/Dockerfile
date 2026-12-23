FROM mmb-l0-base:v1
COPY verify.py verify_spec.json test.sh /tests/
RUN mkdir -p /workspace/submission && chmod 700 /tests && chmod +x /tests/test.sh
