FROM vllm/vllm-openai@sha256:20fdb089454afbb324efa4110a2c025ff7b27cc1a086e07aa580b18df8ad1ce1

RUN python3 -m pip install --no-cache-dir --no-deps vllm-gguf-plugin==0.0.5 \
    && python3 -c "from importlib.metadata import version; assert version('vllm') == '0.34.0'; assert version('vllm-gguf-plugin') == '0.0.5'"

COPY serve.py /opt/egia-redactor/serve.py

ENTRYPOINT ["python3", "/opt/egia-redactor/serve.py"]
