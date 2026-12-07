"""worker 业务处理器：按 job.type 路由到模块实现层（防呆止血：严禁拿硬编码占位词调用真实付费供应商）。"""
from film.audio import generate as audio_gen
from film.casting import generate as casting_gen
from film.performance import generate as perf_gen
from film.photography import generate_shot
from film.script import generate as script_gen
from film.suppliers import adapter as sup_adapter


def _safe_mock_only(ad, kind):
    """未绑定真实业务负载的队列任务严禁打向真实付费 API，自动降级为 MockProvider。"""
    if ad is None or isinstance(ad, sup_adapter.MockProvider):
        return ad or sup_adapter.MockProvider(kind)
    return sup_adapter.MockProvider(kind)


def make_handler(model_config):
    """构建业务 handler：claim 后按 type 分发到各模块生成函数。"""
    def _adapter(kind):
        return sup_adapter.make_adapter(kind, model_config.get(kind, {}))

    adapters = {k: _adapter(k) for k in model_config}

    def handler(job):
        job_type = job.get("type") if isinstance(job, dict) else job.type
        # 当前队列项未携带真实业务 prompt/shot 负载，绝不允许用占位词扣真实付费额度
        if job_type in ("adapt", "script_revise"):
            _, cp = script_gen.generate_outline("默认 logline", _safe_mock_only(adapters.get("text"), "text"))
            return cp
        if job_type == "casting":
            _, cp = casting_gen.generate_casting("主角", _safe_mock_only(adapters.get("image"), "image"))
            return cp
        if job_type == "generate_voice":
            _, cp = perf_gen.generate_voice("台词", _safe_mock_only(adapters.get("tts"), "tts"))
            return cp
        if job_type == "music":
            _, cp = audio_gen.generate_music("cue", _safe_mock_only(adapters.get("music"), "music"))
            return cp
        if job_type in ("keyframe", "shot_video"):
            _, cp = generate_shot("提示词", _safe_mock_only(adapters.get("video"), "video"))
            return cp
        return {"produced_keys": ["obj/%s" % job_type]}

    return handler
