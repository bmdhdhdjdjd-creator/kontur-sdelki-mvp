FROM python:3.14-slim-trixie AS inference
ADD --checksum=sha256:68014731fa55d175a907b4ece891da0523ac4cc6e323e90bd3d442076c5d2a1c https://github.com/ggml-org/llama.cpp/releases/download/b13335/llama-b13335-bin-ubuntu-x64.tar.gz /tmp/runtime.tar.gz
RUN mkdir -p /opt/llama && tar xzf /tmp/runtime.tar.gz --strip-components=1 -C /opt/llama
ADD --checksum=sha256:1c15a88244c9e852516e5ba0e394fc97f2182f1f2757413fb99fe6a9214c033b https://huggingface.co/unsloth/Qwen3-0.6B-GGUF/resolve/50968a4468ef4233ed78cd7c3de230dd1d61a56b/Qwen3-0.6B-Q6_K.gguf /opt/model/qwen.gguf
RUN chmod 444 /opt/model/qwen.gguf

FROM python:3.14-slim-trixie
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 libcurl4t64 fonts-dejavu-core && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY api/requirements.txt api/requirements.txt
RUN pip install --no-cache-dir -r api/requirements.txt && useradd --create-home --uid 10001 kontur
COPY --from=inference /opt/ /opt/
RUN /opt/llama/llama-completion -m /opt/model/qwen.gguf -p hello -t 2 -c 512 -n 2 --no-conversation --no-warmup
COPY api api
COPY docs docs
USER kontur
EXPOSE 8001
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8001/healthz')"
CMD ["sh", "-c", "exec python -m uvicorn ${KONTUR_APP:-api.deploy:app} --host 0.0.0.0 --port 8001 --no-access-log"]
