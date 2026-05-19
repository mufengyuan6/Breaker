# 破浪·Breaker 多阶段构建镜像
# Stage 1: 前端构建
FROM node:22-alpine AS frontend-builder
WORKDIR /frontend
COPY frontend/package.json ./
RUN npm install
COPY frontend/ ./
RUN npm run build

# Stage 2: Python 后端 + 前端静态文件
FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# 依赖优先层
COPY requirements.txt requirements-dev.txt ./
RUN pip install --no-cache-dir -r requirements-dev.txt

# 后端源码
COPY app/ ./app/
COPY configs/ ./configs/
COPY pyproject.toml ./

# 前端构建产物（从 Stage1 拷贝）
COPY --from=frontend-builder /frontend/dist/ /app/frontend/dist/

# 暴露 FastAPI 端口
EXPOSE 8000

# 默认运行 FastAPI + 静态文件
CMD ["python", "-m", "uvicorn", "app.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
