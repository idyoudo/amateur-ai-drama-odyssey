# 自托管模型标准 HTTP 接入契约（O8 低成本外置协议边界）

> **设计原则（五角色选举决议 O8 1:4 淘汰后的 10% 成本替代方案）**：
> AADO 控制面坚持轻量无 GPU 架构，**绝不在主仓库中硬编码 ComfyUI Workflow JSON 节点图或自托管推理驱动**（黑名单 B12）。
> 若工作室/企业拥有自有 GPU 集群（如本地 ComfyUI / RunPod / Modal 跑开源 Flux Kontext / Wan 2.6 / CosyVoice），只需在 GPU 推理侧架设一层薄 HTTP 网关对齐下方标准协议，即可直接复用 AADO 既有 `OpenAICompatImage` 与 `AsyncVideoProvider` / `AsyncTaskProvider` 无缝接入，**主仓零代码修改**。

---

## 一、自托管生图端点契约（对接 `OpenAICompatImage`）

在 AADO「模型与预算」配置中心填好自建网关 `api_url`（如 `https://gpu.studio.local/v1`）、`api_key` 与 `model` 名称即可。

- **请求**：`POST {api_url}/images/generations`
  - Header：`Authorization: Bearer <api_key>`、`Content-Type: application/json`
  - Body：
    ```json
    {
      "model": "flux-kontext-studio",
      "prompt": "经 AADO O5 方言编译器清洗后的提示词",
      "negative_prompt": "watermark, text, blurry",
      "size": "1080x1920",
      "n": 1,
      "reference_images": ["https://.../anchor.png"]
    }
    ```
- **成功响应（HTTP 200）**：
  ```json
  {
    "data": [
      { "url": "https://gpu.studio.local/outputs/img_001.png" }
    ],
    "usage": { "image_count": 1 }
  }
  ```
  *(也可返回 `b64_json`，由 AADO `media_cache` 原子落盘)*

---

## 二、自托管异步视频端点契约（对接 `AsyncVideoProvider`）

- **1) 提交任务**：`POST {api_url}/videos/generations`
  - Body：
    ```json
    {
      "model": "wan2.6-local-i2v",
      "prompt": "动作提示词",
      "negative_prompt": "watermark, subtitle",
      "reference_images": ["https://.../first_frame.png"],
      "last_frame_url": "https://.../last_frame.png",
      "audio_url": "https://.../dialogue.wav",
      "duration": 5,
      "aspect_ratio": "9:16",
      "resolution": "720P"
    }
    ```
  - 响应：`{ "id": "task_abc123", "status": "queued" }`
- **2) 轮询状态**：`GET {api_url}/videos/generations/{task_id}`
  - 运行中：`{ "id": "task_abc123", "status": "running" }`
  - 成功：`{ "id": "task_abc123", "status": "succeeded", "video_url": "https://.../out.mp4" }`
  - 失败：`{ "id": "task_abc123", "status": "failed", "error": "OOM or invalid node" }`（AADO 识别 `failed` 后立即止损快停）

---

## 三、接入安全与质量红线

1. **SSRF 安全边界**：自托管网关若部署在内网，请通过白名单 HTTPS 反代暴露给 AADO Worker，避免直接返回被 `media_cache.is_safe_remote_url` 拦截的回环/私有 IP。
2. **输出必须过门禁**：所有自托管产出的图像/视频无差别经过 AADO Tier-1 `clip_qc`（含 B4 多格拼图拦截）、K1 色偏门禁与 VLM 审片，确保不拉低商业成片底线。
3. **推荐封装方式**：在 GPU 服务器侧使用 `comfyui-api` / `FastAPI` 80 行薄代理将 ComfyUI `/prompt` + `/history` + `/view` 转换为上述标准接口，节点版本升级与显存管理完全隔离在推理侧。

---

## 四、变更记录

| 日期 | 修订人 | 变更内容 |
|------|--------|----------|
| 2026-12-11 | Agent | 建立《自托管模型标准 HTTP 接入契约》，作为五角色选举淘汰 O8 后的零代码外置协议替代方案 |
