FROM mmb-l0-base:v1
USER root
COPY . /tests/
RUN chmod +x /tests/test.sh && chmod 600 /tests/gold.json && chmod 755 /tests && chmod -R a+rX /tests/data
ENTRYPOINT []
CMD ["bash", "/tests/test.sh"]
