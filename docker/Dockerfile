# AADO 控制面/worker 镜像（Python 3.12-slim，代码兼容 3.9）
FROM python:3.12-slim

WORKDIR /app

# 媒体工具链：ffmpeg/ffprobe（单集成片 MP4 合成）+ 中文字体（文泉驿正黑，体积小、烧录字幕清晰）
RUN sed -i 's|deb.debian.org|mirrors.aliyun.com|g; s|security.debian.org|mirrors.aliyun.com|g' /etc/apt/sources.list.d/debian.sources 2>/dev/null || true \
    && apt-get update && apt-get install -y --no-install-recommends ffmpeg fonts-wqy-zenhei \
    && rm -rf /var/lib/apt/lists/*

# 依赖：后端（SQLAlchemy/FastAPI/uvicorn）+ 媒体核心（numpy/Pillow）
COPY requirements.txt ./
COPY demo/requirements.txt ./demo-requirements.txt
RUN pip install --no-cache-dir -i https://mirrors.aliyun.com/pypi/simple/ --trusted-host mirrors.aliyun.com -r requirements.txt -r demo-requirements.txt

# 代码与免版权商业音频素材库
COPY film/ ./film/
COPY apps/ ./apps/
COPY assets/ ./assets/
COPY alembic/ ./alembic/
COPY alembic.ini ./

# 默认起 API；worker 服务用 command 覆盖
CMD ["uvicorn", "apps.api.main:app", "--host", "0.0.0.0", "--port", "4000"]
