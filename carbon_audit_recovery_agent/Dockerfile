FROM carbon-audit-pipeline:0.9.3

USER root
WORKDIR /recovery_agent
COPY carbon_audit_recovery_agent/agent.py /recovery_agent/agent.py
RUN mkdir -p /work /audit && chown -R runner:runner /recovery_agent /work /audit

USER runner
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENTRYPOINT ["python", "/recovery_agent/agent.py"]
CMD ["--input-dir", "/input", "--output-dir", "/output", "--key-file", "/secrets/internal_llm.txt", "--audit-dir", "/audit"]
