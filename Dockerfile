FROM node:22-bookworm

# ── System packages ──
RUN apt-get update && apt-get install -y --no-install-recommends \
    python3 python3-pip python3-venv \
    poppler-utils \
    git autoconf automake libtool texinfo \
    && rm -rf /var/lib/apt/lists/*

# ── LibreDWG (dwg2dxf / dxf2dwg) ──
RUN git clone --depth 1 --recurse-submodules https://github.com/LibreDWG/libredwg /tmp/libredwg \
    && cd /tmp/libredwg \
    && autoreconf -is \
    && ./configure --disable-docs \
    && make -j$(nproc) \
    && make install \
    && ldconfig \
    && rm -rf /tmp/libredwg

# ── Python packages ──
RUN pip3 install --break-system-packages ezdxf Pillow pdf2image

# ── Claude CLI (global install) ──
RUN npm install -g @anthropic-ai/claude-code

# ── Application ──
WORKDIR /app

# Copy application files
COPY stair_server.js stair_editor.html stair_export.py parse_dxf.py extract_template.py ./
COPY package.json entrypoint.sh ./
RUN chmod +x entrypoint.sh

# Copy test files and optional docs
COPY 測試集/ ./測試集/
COPY 樓梯手稿辨識規則.md* ./

EXPOSE 3847

HEALTHCHECK --interval=30s --timeout=5s \
  CMD curl -f http://localhost:3847/ || exit 1

ENTRYPOINT ["./entrypoint.sh"]
