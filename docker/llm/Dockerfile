FROM vllm/vllm-openai:latest

RUN python3 -m pip install --no-deps vllm-gguf-plugin==0.0.5

COPY docker/llm/serve.py /opt/egia/serve.py
ENTRYPOINT ["python3", "/opt/egia/serve.py"]
