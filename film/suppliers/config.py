"""模型/供应商配置（env 为部署默认，API/页面可覆盖）。

每个模型 kind 三项：model / api_key / api_url；三项中 model+api_key 齐备才算「已配置」，
否则该 kind 走 MockProvider（无凭据自证链路）。依据：PRD/M17、docs/designs/数据模型.md §四 suppliers。
"""
import os

MODEL_KINDS = ("text", "video", "image", "tts", "music", "lipsync")

# 极简分层：新手落地只需先配 3 个核心模型（文本/图像/视频），其余 3 类可按需跳过或后补
CORE_KINDS = ("text", "image", "video")
OPTIONAL_KINDS = ("tts", "music", "lipsync")

OPTIONAL_SKIP_REASONS = {
    "tts": "可选：若视频模型已带原生对白/声效（Wan 3.0 / Seedance 2.5 / Veo 3.1），可先不配；做漫剧旁白时复用同一云厂商 Key 即可。",
    "music": "可去掉：商业短剧 95% 直接在剪映/达芬奇使用平台免版权商用曲库 + 视频原生环境音，无需单独接音乐 API，也避开版权雷区。",
    "lipsync": "可去掉：新一代主流视频模型已原生支持音画同步开口；远景/侧脸/过肩镜头本就不做口型，仅极端特写精修时才需启用。",
}

# 一键极简套餐：用 1 个主流平台的 1 个 API Key 配齐 3 个核心模型（可选同步带上语音）
STARTER_BUNDLES = [
    {
        "id": "dashscope_onekey",
        "name": "阿里云百炼 · 1 个 Key 全包（新手首选）",
        "group": "国内厂商",
        "site": "dashscope.aliyuncs.com",
        "key_count": 1,
        "summary": "1 个百炼 Key 同时配齐旗舰剧本（Qwen4-Max）+ 专业定妆/关键帧（Wan 2.7 Image Pro）+ 原生音画视频（通义万相 Wan 3.0）；可一键附带 Qwen-Audio 3.0 Plus 语音。",
        "why": "国内直连稳定、1 个 Token Plan 套餐全覆盖，Wan 3.0 原生带音频，免配口型和音乐模型。",
        "api_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "models": {
            "text": {"name": "百炼·Qwen4-Max", "model": "qwen4-max",
                     "api_url": "https://dashscope.aliyuncs.com/compatible-mode/v1"},
            "image": {"name": "百炼·万相 2.7 Image Pro", "model": "wan2.7-image-pro",
                      "api_url": "https://dashscope.aliyuncs.com/api/v1"},
            "video": {"name": "百炼·通义万相 Wan 3.0", "model": "wan3.0-video",
                      "api_url": "https://dashscope.aliyuncs.com/api/v1"},
            "tts": {"name": "百炼·Qwen 语音 3.0 Plus", "model": "qwen-audio-3.0-tts-plus",
                    "api_url": "https://dashscope.aliyuncs.com/api/v1"},
        },
    },
    {
        "id": "volcengine_onekey",
        "name": "火山方舟 · 字节短剧套件（漫剧/红果推荐）",
        "group": "国内厂商",
        "site": "volcengine.com",
        "key_count": 1,
        "summary": "1 个火山方舟 Key 配齐豆包文本 + Seedream 5.0 关键帧 + Seedance 2.5 视频（50 参考图强角色一致性 + 原生音频）；可选豆包语音。",
        "why": "字节即梦/红果同源底座，角色一致性与写实/漫剧画风表现突出，适合 60 集长线连载。",
        "api_url": "https://ark.cn-beijing.volces.com/api/v3",
        "models": {
            "text": {"name": "方舟·豆包 Seed", "model": "doubao-seed-1-6"},
            "image": {"name": "方舟·Seedream 5.0 Flash", "model": "doubao-seedream-5-0-flash-260915"},
            "video": {"name": "方舟·Seedance 2.5", "model": "doubao-seedance-2-5-260628"},
            "tts": {"name": "方舟·豆包语音", "model": "seed-tts"},
        },
    },
    {
        "id": "gateway_302_onekey",
        "name": "302.AI 聚合网关 · 1 个 Key 混搭顶流",
        "group": "第三方平台",
        "site": "302.ai",
        "key_count": 1,
        "summary": "1 个中转 Key 跨厂商混搭顶流模型（剧本 + 图像 + Wan 3.0 视频），不用逐家注册和充值。",
        "why": "适合先花小预算做 1–3 集样片验证，验证能跑通后再切各家官方账号降本。",
        "api_url": "https://api.302.ai/v1",
        "models": {
            "text": {"name": "302·旗舰文本", "model": "gpt-6-astra"},
            "image": {"name": "302·旗舰生图", "model": "gpt-image-2.5-sunburst"},
            "video": {"name": "302·Wan 3.0 视频", "model": "wan3.0-video"},
            "tts": {"name": "302·标准语音", "model": "tts-1"},
        },
    },
    {
        "id": "google_onekey",
        "name": "Google Gemini 全家桶（海外画质/出海首选）",
        "group": "海外厂商",
        "site": "ai.google.dev",
        "key_count": 1,
        "summary": "1 个 Gemini Key 覆盖 Gemini 3.1 Pro 编剧 + Gemini Image (Nano Banana) 皮克斯级多参考图定妆/分镜 + Veo 3.1 原生音画视频。",
        "why": "多图角色/道具一致性与电影级审美领先（约 ¥0.28/张），搭配商业混动档单集仅需 ¥18–32。",
        "api_url": "https://generativelanguage.googleapis.com/v1beta/openai",
        "models": {
            "text": {"name": "Google·Gemini 3.1 Pro", "model": "gemini-3.1-pro"},
            "image": {"name": "Google·Gemini Image (Nano Banana)", "model": "gemini-2.5-flash-image",
                      "api_url": "https://generativelanguage.googleapis.com/v1beta"},
            "video": {"name": "Google·Veo 3.1", "model": "veo-3.1-generate-001",
                      "api_url": "https://generativelanguage.googleapis.com/v1beta"},
        },
    },
]

_ENV_PREFIX = {"text": "TEXT", "video": "VIDEO", "image": "IMAGE", "tts": "TTS",
               "music": "MUSIC", "lipsync": "LIPSYNC"}

# 能力矩阵字段（供页面展示与路由判断，对齐 M17.1-F04）
CAPABILITY_FIELDS = ("reference_image", "first_last_frame", "multi_shot",
                     "camera_control", "native_audio", "timestamp")


# 供应商预设（选厂商 → 自动填 api_url 与推荐 model，用户只需填 api_key）
# group 用于页面分组；note 提示协议/授权/端点限制；不在目录中的厂商走「自定义配置」
GROUP_CN = "国内厂商"
GROUP_INTL = "海外厂商"
GROUP_THIRD = "第三方平台"
PROVIDER_GROUPS = (GROUP_CN, GROUP_INTL, GROUP_THIRD)


def _preset(vendor, model, api_url, group, site, note=""):
    return {"vendor": vendor, "model": model, "api_url": api_url,
            "group": group, "site": site, "note": note}


PRESETS = {
    "text": [
        _preset("通义千问 Qwen4-Max（百炼旗舰）", "qwen4-max",
                "https://dashscope.aliyuncs.com/compatible-mode/v1", GROUP_CN,
                "dashscope.aliyuncs.com", "文本生成 · 推理 · 视觉理解旗舰"),
        _preset("通义千问（DashScope）", "qwen3-max",
                "https://dashscope.aliyuncs.com/compatible-mode/v1", GROUP_CN,
                "dashscope.aliyuncs.com"),
        _preset("DeepSeek", "deepseek-v4-pro", "https://api.deepseek.com/v1",
                GROUP_CN, "deepseek.com"),
        _preset("月之暗面 Kimi", "kimi-k3", "https://api.moonshot.cn/v1",
                GROUP_CN, "moonshot.cn"),
        _preset("智谱 GLM", "glm-4-plus", "https://open.bigmodel.cn/api/paas/v4",
                GROUP_CN, "bigmodel.cn"),
        _preset("百度千帆", "ernie-4.5-turbo", "https://qianfan.baidubce.com/v2",
                GROUP_CN, "qianfan.baidubce.com"),
        _preset("火山方舟（豆包）", "doubao-seed-1-6",
                "https://ark.cn-beijing.volces.com/api/v3", GROUP_CN, "volcengine.com"),
        _preset("腾讯混元", "hunyuan-turbos-latest",
                "https://api.hunyuan.cloud.tencent.com/v1", GROUP_CN, "cloud.tencent.com"),
        _preset("MiniMax", "abab6.5s-chat", "https://api.minimax.chat/v1",
                GROUP_CN, "minimax.chat"),
        _preset("讯飞星火", "4.0Ultra", "https://spark-api-open.xf-yun.com/v1",
                GROUP_CN, "xf-yun.com"),
        _preset("商汤日日新", "SenseChat-5", "https://api.sensenova.cn/compatible-mode/v1",
                GROUP_CN, "sensenova.cn"),
        _preset("OpenAI", "gpt-6-astra", "https://api.openai.com/v1", GROUP_INTL, "openai.com",
                "以 OpenAI 文档为准"),
        _preset("Anthropic Claude", "claude-fable-5-1", "https://api.anthropic.com/v1",
                GROUP_INTL, "anthropic.com", "原生协议，需兼容网关"),
        _preset("Google Gemini", "gemini-3.1-pro",
                "https://generativelanguage.googleapis.com/v1beta/openai",
                GROUP_INTL, "ai.google.dev"),
        _preset("xAI Grok", "grok-4", "https://api.x.ai/v1", GROUP_INTL, "x.ai"),
        _preset("Mistral", "mistral-large-latest", "https://api.mistral.ai/v1",
                GROUP_INTL, "mistral.ai"),
        _preset("Cohere", "command-r-plus", "https://api.cohere.ai/compatibility/v1",
                GROUP_INTL, "cohere.com"),
        _preset("OpenRouter", "openrouter/auto", "https://openrouter.ai/api/v1",
                GROUP_THIRD, "openrouter.ai"),
        _preset("硅基流动", "Qwen/Qwen3-235B-A22B", "https://api.siliconflow.cn/v1",
                GROUP_THIRD, "siliconflow.cn"),
        _preset("302.AI", "gpt-6-astra", "https://api.302.ai/v1", GROUP_THIRD, "302.ai"),
        _preset("AiHubMix", "gpt-6-astra", "https://aihubmix.com/v1", GROUP_THIRD, "aihubmix.com"),
        _preset("OhMyGPT", "gpt-6-astra", "https://api.ohmygpt.com/v1", GROUP_THIRD, "ohmygpt.com"),
    ],
    "image": [
        _preset("豆包 Seedream 5.0 Pro", "doubao-seedream-5-0-pro-260628",
                "https://ark.cn-beijing.volces.com/api/v3", GROUP_CN, "volcengine.com",
                "最多 10 张参考图 · 2K · 质量优先"),
        _preset("豆包 Seedream 5.0 Flash", "doubao-seedream-5-0-flash-260915",
                "https://ark.cn-beijing.volces.com/api/v3", GROUP_CN, "volcengine.com",
                "速度快、成本低"),
        _preset("通义万相 Wan 2.5", "wan2.5-t2i-preview",
                "https://dashscope.aliyuncs.com/compatible-mode/v1", GROUP_CN,
                "dashscope.aliyuncs.com", "低成本中文排版；纯文生图"),
        _preset("千问 Qwen-Image 3.0 Pro", "qwen-image-3.0-pro",
                "https://dashscope.aliyuncs.com/compatible-mode/v1", GROUP_CN,
                "dashscope.aliyuncs.com", "10px 中文小字 · 1K ¥0.25 / 2K ¥0.5"),
        _preset("通义万相 Wan 2.7 Image Pro", "wan2.7-image-pro",
                "https://dashscope.aliyuncs.com/api/v1", GROUP_CN,
                "dashscope.aliyuncs.com", "百炼专业写实与分镜定妆（DashScope 原生）"),
        _preset("智谱 CogView", "cogview-3-plus",
                "https://open.bigmodel.cn/api/paas/v4", GROUP_CN, "bigmodel.cn"),
        _preset("腾讯混元生图", "hunyuan-image",
                "https://api.hunyuan.cloud.tencent.com/v1", GROUP_CN, "cloud.tencent.com"),
        _preset("可灵图片", "kling-image", "https://api.klingai.com/v1", GROUP_CN,
                "klingai.com"),
        _preset("MiniMax 图像", "image-01", "https://api.minimax.chat/v1",
                GROUP_CN, "minimax.chat"),
        _preset("OpenAI GPT Image 2.5", "gpt-image-2.5-sunburst",
                "https://api.openai.com/v1", GROUP_INTL, "openai.com",
                "盲测质量第一梯队；需账号权限"),
        _preset("Google Gemini 2.5 Flash Image（Nano Banana 官方推荐）", "gemini-2.5-flash-image",
                "https://generativelanguage.googleapis.com/v1beta", GROUP_INTL,
                "ai.google.dev", "多参考图角色/道具强一致 · 约 ¥0.28/张 · 原生适配器已内置"),
        _preset("Google Gemini 3 Pro Image（Nano Banana Pro 旗舰）", "gemini-3-pro-image-preview",
                "https://generativelanguage.googleapis.com/v1beta", GROUP_INTL,
                "ai.google.dev", "皮克斯/电影级最高画质多图参考一致性 · 原生适配器已内置"),
        _preset("Black Forest Labs FLUX 3", "flux-3", "https://api.bfl.ai/v1",
                GROUP_INTL, "bfl.ai", "需确认端点"),
        _preset("Stability AI", "sd3.5-large", "https://api.stability.ai/v2beta",
                GROUP_INTL, "stability.ai"),
        _preset("Replicate", "flux-schnell", "https://api.replicate.com/v1",
                GROUP_INTL, "replicate.com"),
        _preset("硅基流动", "Kwai-Kolors/Kolors", "https://api.siliconflow.cn/v1",
                GROUP_THIRD, "siliconflow.cn"),
        _preset("OpenRouter", "gemini-2.5-flash-image", "https://openrouter.ai/api/v1",
                GROUP_THIRD, "openrouter.ai", "以网关模型名为准"),
        _preset("302.AI", "gpt-image-2.5-sunburst", "https://api.302.ai/v1",
                GROUP_THIRD, "302.ai"),
    ],
    "video": [
        _preset("通义万相 Wan 3.0", "wan3.0-video",
                "https://dashscope.aliyuncs.com/api/v1", GROUP_CN,
                "dashscope.aliyuncs.com", "30s · 1080p · 原生音频 · 20 个参考素材（DashScope 原生）"),
        _preset("HappyHorse 1.1 R2V（百炼）", "happyhorse-1.1-r2v",
                "https://dashscope.aliyuncs.com/api/v1", GROUP_CN,
                "dashscope.aliyuncs.com", "百炼参考生视频，适合角色一致性备选"),
        _preset("通义万相 Wan 3.0 Prime", "wan3.0-video-prime",
                "https://dashscope.aliyuncs.com/compatible-mode/v1", GROUP_CN,
                "dashscope.aliyuncs.com", "同画质更快；成本约 +40%"),
        _preset("豆包 Seedance 2.5", "doubao-seedance-2-5-260628",
                "https://ark.cn-beijing.volces.com/api/v3", GROUP_CN, "volcengine.com",
                "30s · 50 个参考素材 · 身份一致性"),
        _preset("可灵 Kling 4.0", "kling-4.0", "https://api-beijing.klingai.com", GROUP_CN,
                "klingai.com", "3–30s · 1080p/4K · 首尾帧+Omni 多图参考（最新 4.0 协议）"),
        _preset("可灵 Kling 3", "kling-v3", "https://api-beijing.klingai.com/v1", GROUP_CN,
                "klingai.com", "旧版 v1 协议兼容"),
        _preset("MiniMax H3", "MiniMax-H3", "https://api.minimax.chat/v1",
                GROUP_CN, "minimax.chat", "开放权重 · 2K · 原生音频"),
        _preset("Vidu", "vidu-1.5", "https://api.vidu.cn/v1", GROUP_CN, "vidu.cn"),
        _preset("智谱 CogVideoX", "cogvideox-3", "https://open.bigmodel.cn/api/paas/v4",
                GROUP_CN, "bigmodel.cn"),
        _preset("腾讯混元视频", "hunyuan-video",
                "https://api.hunyuan.cloud.tencent.com/v1", GROUP_CN, "cloud.tencent.com"),
        _preset("Google Veo 3.1", "veo-3.1-generate-001",
                "https://generativelanguage.googleapis.com/v1beta", GROUP_INTL,
                "ai.google.dev", "4K · 原生音频 · 4–8s"),
        _preset("Google Gemini Omni 1.1", "gemini-omni-1.1-flash",
                "https://generativelanguage.googleapis.com/v1beta", GROUP_INTL,
                "ai.google.dev", "40s · 4K · 可编辑"),
        _preset("Runway", "gen-4", "https://api.dev.runwayml.com/v1", GROUP_INTL, "runwayml.com"),
        _preset("Luma", "ray-2", "https://api.lumalabs.ai/dream-machine/v1",
                GROUP_INTL, "lumalabs.ai"),
        _preset("Stability AI", "stable-video", "https://api.stability.ai/v2beta",
                GROUP_INTL, "stability.ai"),
        _preset("Replicate", "bytedance/seedance-2.5", "https://api.replicate.com/v1",
                GROUP_INTL, "replicate.com", "以网关模型名为准"),
        _preset("302.AI", "wan3.0-video", "https://api.302.ai/v1", GROUP_THIRD, "302.ai"),
    ],
    "tts": [
        _preset("CosyVoice（DashScope）", "cosyvoice-v3",
                "https://dashscope.aliyuncs.com/compatible-mode/v1", GROUP_CN,
                "dashscope.aliyuncs.com", "开源/自托管可选"),
        _preset("Qwen-Audio-3.0-TTS-Plus（百炼）", "qwen-audio-3.0-tts-plus",
                "https://dashscope.aliyuncs.com/api/v1", GROUP_CN,
                "dashscope.aliyuncs.com", "百炼 Token Plan 旗舰情感配音（DashScope 原生）"),
        _preset("Qwen-Audio-3.1-TTS-Plus", "qwen-audio-3.1-tts-plus",
                "https://dashscope.aliyuncs.com/compatible-mode/v1", GROUP_CN,
                "dashscope.aliyuncs.com", "中文性价比 · 克隆榜第 2"),
        _preset("豆包语音", "seed-tts", "https://ark.cn-beijing.volces.com/api/v3",
                GROUP_CN, "volcengine.com"),
        _preset("讯飞语音", "spark-tts", "https://spark-api-open.xf-yun.com/v1",
                GROUP_CN, "xf-yun.com"),
        _preset("腾讯云语音", "tts", "https://tts.tencentcloudapi.com", GROUP_CN,
                "cloud.tencent.com", "非 OpenAI 协议，需适配器"),
        _preset("MiniMax Speech 2.8 HD", "speech-2.8-hd", "https://api.minimax.chat/v1",
                GROUP_CN, "minimax.chat", "角色克隆 · 32 语种"),
        _preset("OpenAI", "tts-1", "https://api.openai.com/v1", GROUP_INTL, "openai.com"),
        _preset("ElevenLabs", "eleven_v4_turbo", "https://api.elevenlabs.io/v1",
                GROUP_INTL, "elevenlabs.io", "多语言/情感"),
        _preset("HeyGen Voice", "heygen-voice", "https://api.heygen.com/v2",
                GROUP_INTL, "heygen.com", "克隆榜第 1；价格高"),
        _preset("Azure OpenAI", "tts", "https://<resource>.openai.azure.com/openai/v1",
                GROUP_INTL, "azure.microsoft.com", "替换 resource 子域"),
        _preset("Google Cloud TTS", "tts", "https://texttospeech.googleapis.com/v1",
                GROUP_INTL, "cloud.google.com", "非 OpenAI 协议，需适配器"),
        _preset("硅基流动", "FunAudioLLM/CosyVoice2-0.5B", "https://api.siliconflow.cn/v1",
                GROUP_THIRD, "siliconflow.cn"),
        _preset("302.AI", "tts-1", "https://api.302.ai/v1", GROUP_THIRD, "302.ai"),
    ],
    "music": [
        _preset("ACE-Step 1.5", "ace-step-1.5", "http://localhost:8001/v1", GROUP_CN,
                "github.com/ace-step", "MIT · <4GB 显存 · 可带人声"),
        _preset("Suno", "suno-v6", "https://api.suno.ai/v1", GROUP_INTL, "suno.ai",
                "质量领先；无官方 API，第三方非官方"),
        _preset("Mureka", "mureka-v9", "https://api.mureka.ai/v1", GROUP_INTL, "mureka.ai",
                "官方 API 带商用授权"),
        _preset("ElevenLabs Music", "eleven-music-v2.5", "https://api.elevenlabs.io/v1",
                GROUP_INTL, "elevenlabs.io", "不含影视/广播；$0.15/分钟"),
        _preset("Google Lyria", "lyria-3.5", "https://generativelanguage.googleapis.com/v1beta",
                GROUP_INTL, "ai.google.dev", "最便宜官方 API；SynthID"),
        _preset("Stability Audio", "stable-audio-3", "https://api.stability.ai/v2beta",
                GROUP_INTL, "stability.ai", "无人声；收入门槛"),
        _preset("Replicate MusicGen", "meta/musicgen", "https://api.replicate.com/v1",
                GROUP_INTL, "replicate.com"),
        _preset("302.AI", "suno-v6", "https://api.302.ai/v1", GROUP_THIRD, "302.ai"),
    ],
    "lipsync": [
        _preset("可灵 Avatar 2.0", "kling-avatar-2.0", "https://api.klingai.com/v1",
                GROUP_CN, "klingai.com", "生成式数字人"),
        _preset("Sync.so", "sync-2.0", "https://api.sync.so/v2", GROUP_INTL, "sync.so",
                "实拍同步准确度标杆；约 $0.04/秒"),
        _preset("HeyGen Avatar IV", "avatar-iv", "https://api.heygen.com/v2", GROUP_INTL,
                "heygen.com", "单人口播/翻译"),
        _preset("D-ID", "talks", "https://api.d-id.com", GROUP_INTL, "d-id.com"),
        _preset("Runway Act-Two", "act-two", "https://api.dev.runwayml.com/v1",
                GROUP_INTL, "runwayml.com", "表演驱动/表情动作"),
        _preset("Hedra", "character-3", "https://api.hedra.com/v1", GROUP_INTL,
                "hedra.com", "一张图生成表演"),
        _preset("OmniHuman 2.0", "omnihuman-2.0", "https://ark.cn-beijing.volces.com/api/v3",
                GROUP_CN, "volcengine.com", "BytePlus · 单镜最长 5 分钟"),
        _preset("Replicate", "sync/lipsync", "https://api.replicate.com/v1",
                GROUP_INTL, "replicate.com"),
        _preset("302.AI", "kling-lipsync", "https://api.302.ai/v1", GROUP_THIRD, "302.ai"),
    ],
}


def load_from_env():
    """从环境变量读取模型参数 → {kind: {model, api_key, api_url}}。"""
    cfg = {}
    for kind in MODEL_KINDS:
        p = _ENV_PREFIX[kind]
        cfg[kind] = {
            "model": os.environ.get("%s_MODEL" % p, ""),
            "api_key": os.environ.get("%s_API_KEY" % p, ""),
            "api_url": os.environ.get("%s_API_URL" % p, ""),
        }
    return cfg


def is_configured(kind_cfg):
    """model + api_key 齐备才算已配置。"""
    return bool(kind_cfg.get("model")) and bool(kind_cfg.get("api_key"))


def available_kinds(cfg):
    """返回已完整配置的 kind 列表（其余走 Mock）。"""
    return [k for k in MODEL_KINDS if is_configured(cfg.get(k, {}))]


def core_ready(cfg):
    """核心 3 类（text/image/video）是否已全部配置。"""
    return all(is_configured(cfg.get(k, {})) for k in CORE_KINDS)


def get_starter_bundle(bundle_id):
    """按 id 获取极简一键套餐，未找到返回 None。"""
    for b in STARTER_BUNDLES:
        if b["id"] == bundle_id:
            return b
    return None


def expand_starter_bundle(bundle_id, api_key, include_tts=False, custom_url=""):
    """把 1 个极简套餐展开为 {kind: {name, model, api_url, api_key}}，默认只配核心 3 类。"""
    bundle = get_starter_bundle(bundle_id)
    if bundle is None:
        return None
    kinds = list(CORE_KINDS) + (["tts"] if include_tts else [])
    cu = (custom_url or "").strip().rstrip("/")
    ds_root = ""
    if cu and "aliyuncs.com" in cu.lower():
        for suf in ("/compatible-mode/v1", "/api/v1"):
            if cu.lower().endswith(suf):
                ds_root = cu[:-len(suf)]
                break
    out = {}
    for k in kinds:
        spec = (bundle.get("models") or {}).get(k)
        if not spec:
            continue
        if ds_root and bundle_id == "dashscope_onekey":
            url = ds_root + ("/compatible-mode/v1" if k == "text" else "/api/v1")
        else:
            url = cu or spec.get("api_url") or bundle.get("api_url") or ""
        out[k] = {
            "name": spec["name"],
            "model": spec["model"],
            "api_url": url,
            "api_key": api_key,
        }
    return out


def validate_config(cfg):
    """配置不变量：已配置的 kind 三项字段非空且无重复 model；未配置只提示不报错。"""
    v = []
    models = []
    for kind in MODEL_KINDS:
        c = cfg.get(kind, {})
        if is_configured(c):
            if c["model"] in models:
                v.append("模型 %s 在多个 kind 重复" % c["model"])
            models.append(c["model"])
        elif c.get("model") or c.get("api_key"):
            v.append("%s 配置不完整（model/api_key 需同时填）" % kind)
    return v


# 统一配置方案（ModelProfile）：每次新建只生成 1 条记录，管理 1 套 Key + Base URL + 配套模型，全局单选一键切换
PROFILE_BILLING_MODES = {
    "payg": {"label": "按量通用", "hint": "走按量计费通道，支持正式 API 与批量生产调用"},
    "token_plan": {"label": "Token Plan 套餐", "hint": "抵扣套餐 Credits，用尽即阻断不自动转按量；百炼条款限定编程/智能体交互式使用"},
    "gateway": {"label": "聚合中转", "hint": "第三方聚合网关按次/余额扣费"},
    "custom": {"label": "自定义", "hint": "自托管或自定义兼容端点"},
}

PROFILE_TEMPLATES = [
    {
        "id": "dashscope_payg",
        "name": "阿里云百炼 · 按量通用（推荐生产）",
        "vendor": "dashscope",
        "billing_mode": "payg",
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "models": {
            "text": "qwen4-max",
            "image": "wan2.7-image-pro",
            "video": "wan3.0-video",
            "tts": "qwen-audio-3.0-tts-plus",
        },
        "note": "填普通/业务空间 Key（sk- 或 sk-ws-）；若使用业务空间专属域名（llm-xxx.cn-beijing.maas.aliyuncs.com），直接粘贴即可自动拆分文本与视频端点。",
    },
    {
        "id": "dashscope_token_plan",
        "name": "阿里云百炼 · Token Plan 套餐",
        "vendor": "dashscope",
        "billing_mode": "token_plan",
        "base_url": "https://token-plan.cn-beijing.maas.aliyuncs.com/compatible-mode/v1",
        "models": {
            "text": "qwen4-max",
            "image": "wan2.7-image-pro",
            "video": "wan3.0-video",
            "tts": "qwen-audio-3.0-tts-plus",
        },
        "note": "填套餐专属 Key（sk-sp-）；文本自动走 /compatible-mode/v1，图像/视频/语音自动走 /api/v1 异步接口。注意：用尽阻断，阿里云条款限定交互式工具使用。",
    },
    {
        "id": "volcengine",
        "name": "火山方舟 · Seedance 2.0/2.5",
        "vendor": "volcengine",
        "billing_mode": "payg",
        "base_url": "https://ark.cn-beijing.volces.com/api/v3",
        "models": {
            "text": "doubao-seed-1-6",
            "image": "doubao-seedream-5-0-flash-260915",
            "video": "doubao-seedance-2-5-260628",
            "tts": "seed-tts",
        },
        "note": "Seedance 2.5 最新官方协议（支持 4–30s、多图参考锁主体/道具、去水印）；填火山方舟 API Key，模型名填 doubao-seedance-2-5-260628 或自定义接入点 ep-...。",
    },
    {
        "id": "kling_official",
        "name": "可灵 · Kling 4.0 官方",
        "vendor": "kling",
        "billing_mode": "payg",
        "base_url": "https://api-beijing.klingai.com",
        "models": {
            "video": "kling-4.0",
        },
        "note": "可灵 4.0 最新官方协议（/image-to-video/kling-4.0 与 /omni-video/kling-4.0，支持多关键帧+多图参考，同时向下兼容 kling-v3）；API Key 支持 Bearer Token 或 AccessKey:SecretKey。",
    },
    {
        "id": "vidu_official",
        "name": "生数 · Vidu Q2 官方",
        "vendor": "vidu",
        "billing_mode": "payg",
        "base_url": "https://api.vidu.cn/ent/v2",
        "models": {
            "video": "viduq2-pro",
        },
        "note": "多人同框参考图（最多 7 张）不换脸不串人；官方 Token 鉴权，直接填 Vidu API Key 即可。",
    },
    {
        "id": "gateway_302",
        "name": "302.AI 聚合网关",
        "vendor": "302ai",
        "billing_mode": "gateway",
        "base_url": "https://api.302.ai/v1",
        "models": {
            "text": "gpt-6-astra",
            "image": "gpt-image-2.5-sunburst",
            "video": "wan3.0-video",
            "tts": "tts-1",
        },
        "note": "1 个聚合 Key 混搭多家顶流模型（Seedance / Kling / Veo / Wan），适合快速验证。",
    },
    {
        "id": "google_gemini",
        "name": "Google Gemini · Nano Banana 生图 & Veo 3.1",
        "vendor": "google",
        "billing_mode": "payg",
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
        "models": {
            "text": "gemini-3.1-pro",
            "image": "gemini-2.5-flash-image",
            "video": "veo-3.1-generate-001",
        },
        "note": "多参考图皮克斯级生图（Nano Banana）与 Veo 3.1 标杆；文本走 /v1beta/openai，图像/视频自动走原生 /v1beta；可作为副方案专职 M3/M4 锁母图与关键帧。",
    },
    {
        "id": "custom",
        "name": "自定义配置方案",
        "vendor": "custom",
        "billing_mode": "custom",
        "base_url": "",
        "models": {"text": "", "image": "", "video": "", "tts": ""},
        "note": "任意 OpenAI 兼容或自托管端点。",
    },
]


def detect_billing_mode(api_key="", base_url="", explicit=""):
    """按显式值或 Key/URL 特征识别计费模式（payg / token_plan / gateway / custom）。"""
    ex = str(explicit or "").strip()
    if ex in PROFILE_BILLING_MODES:
        return ex
    k = str(api_key or "").strip().lower()
    u = str(base_url or "").strip().lower()
    if k.startswith("sk-sp-") or "token-plan." in u:
        return "token_plan"
    if "302.ai" in u or "openrouter.ai" in u:
        return "gateway"
    if k.startswith("sk-ws-") or "aliyuncs.com" in u or "volces.com" in u or "googleapis.com" in u:
        return "payg"
    return "custom"


def _dashscope_root(base_url):
    """提取百炼主域名根路径（兼容 /compatible-mode/v1、/api/v1、/apps/anthropic 或裸域名）。"""
    u = str(base_url or "").strip().rstrip("/")
    if not u or "aliyuncs.com" not in u.lower():
        return ""
    low = u.lower()
    for suf in ("/compatible-mode/v1", "/api/v1", "/apps/anthropic", "/v1"):
        if low.endswith(suf):
            return u[:-len(suf)]
    return u


def derive_kind_url(base_url, kind, url_overrides=None):
    """从单条主 Base URL 自动派生各模型类型所需的实际调用端点。"""
    ov = (url_overrides or {}).get(kind) if isinstance(url_overrides, dict) else ""
    if ov and str(ov).strip():
        return str(ov).strip().rstrip("/")
    u = str(base_url or "").strip().rstrip("/")
    if not u:
        return ""
    ds_root = _dashscope_root(u)
    if ds_root:
        return ds_root + ("/compatible-mode/v1" if kind == "text" else "/api/v1")
    low = u.lower()
    if "generativelanguage.googleapis.com" in low:
        root = u[:-len("/openai")] if low.endswith("/openai") else u
        if kind in ("video", "image"):
            return root
        return root + "/openai" if not low.endswith("/openai") else u
    return u


def resolve_profile_config(profile):
    """把 1 条 ModelProfile 展开为运行时 {kind: {model, api_key, api_url, ...}} 映射。"""
    if not isinstance(profile, dict):
        return {}
    models = profile.get("models") if isinstance(profile.get("models"), dict) else {}
    overrides = profile.get("url_overrides") if isinstance(profile.get("url_overrides"), dict) else {}
    base_url = str(profile.get("base_url") or "").strip()
    api_key = str(profile.get("api_key") or "").strip()
    out = {}
    for kind in MODEL_KINDS:
        m = str(models.get(kind) or "").strip()
        if not m:
            continue
        out[kind] = {
            "model": m,
            "api_key": api_key,
            "api_url": derive_kind_url(base_url, kind, overrides),
            "profile_id": profile.get("id"),
            "profile_name": profile.get("name") or "",
            "billing_mode": profile.get("billing_mode") or "custom",
        }
    return out


def validate_profile(data):
    """校验单条配置方案字段，返回违规列表（空列表表示合法）。"""
    errs = []
    name = str(data.get("name") or "").strip()
    if not name:
        errs.append("请填写配置方案名称")
    elif len(name) > 80:
        errs.append("方案名称超长（上限 80 字）")
    base_url = str(data.get("base_url") or "").strip()
    if len(base_url) > 256:
        errs.append("Base URL 超长（上限 256）")
    elif base_url and not base_url.startswith(("http://", "https://")):
        errs.append("Base URL 必须以 http:// 或 https:// 开头")
    api_key = str(data.get("api_key") or "")
    if len(api_key) > 512:
        errs.append("API Key 超长（上限 512）")
    bm = str(data.get("billing_mode") or "").strip()
    if bm and bm not in PROFILE_BILLING_MODES:
        errs.append("计费模式非法：%s" % bm)
    models = data.get("models")
    if models is not None:
        if not isinstance(models, dict):
            errs.append("models 必须是对象")
        else:
            for k, v in models.items():
                if k not in MODEL_KINDS:
                    errs.append("未知模型类型：%s" % k)
                elif v and len(str(v)) > 128:
                    errs.append("%s 模型名超长（上限 128）" % k)
            if not any(str(v or "").strip() for v in models.values()):
                errs.append("至少填写 1 个模型名（如文本或视频模型）")
    overrides = data.get("url_overrides")
    if overrides is not None:
        if not isinstance(overrides, dict):
            errs.append("url_overrides 必须是对象")
        else:
            for k, v in overrides.items():
                if k not in MODEL_KINDS:
                    errs.append("url_overrides 含未知类型：%s" % k)
                elif v and not str(v).strip().startswith(("http://", "https://")):
                    errs.append("%s 的覆盖 URL 必须以 http(s):// 开头" % k)
    return errs
