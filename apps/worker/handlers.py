"""worker 业务处理器：按 job.type 路由到模块实现层（防呆止血：严禁拿硬编码占位词调用真实付费供应商）。"""
from film.audio import generate as audio_gen
from film.casting import generate as casting_gen
from film.performance import generate as perf_gen
from film.photography import generate_shot
from film.script import generate as script_gen
from film.suppliers import adapter as sup_adapter
from film.suppliers import call_logger as sup_call_logger


def _safe_mock_only(ad, kind):
    """未绑定真实业务负载的队列任务严禁打向真实付费 API，自动降级为 MockProvider。"""
    if ad is None or isinstance(ad, sup_adapter.MockProvider):
        return ad or sup_adapter.MockProvider(kind)
    return sup_adapter.MockProvider(kind)


def make_handler(model_config, queue=None):
    """构建业务 handler：claim 后按 type 分发到各模块生成函数。"""
    def _adapter(kind):
        return sup_adapter.make_adapter(kind, model_config.get(kind, {}))

    adapters = {k: _adapter(k) for k in model_config}

    def handler(job):
        job_type = job.get("type") if isinstance(job, dict) else job.type
        j_pid = job.get("project_id") if isinstance(job, dict) else getattr(job, "project_id", None)
        j_eid = job.get("episode_id") if isinstance(job, dict) else getattr(job, "episode_id", None)
        j_sid = job.get("shot_id") if isinstance(job, dict) else getattr(job, "shot_id", None)
        with sup_call_logger.call_context(project_id=j_pid, episode_id=j_eid, shot_id=j_sid, default_action=job_type or "worker_job", replace=True):
            if job_type == "auto_produce":
                # M13 真实持久化单集全自动制片任务：直接委托 services.orchestrator（解耦 Worker 对 apps.api.main 的反向依赖）
                from apps.api.services import orchestrator as auto_orch
                jid = job.get("id") if isinstance(job, dict) else job.id
                epoch = job.get("lease_epoch", 0) if isinstance(job, dict) else getattr(job, "lease_epoch", 0)
                payload = (job.get("payload") if isinstance(job, dict) else getattr(job, "payload", None)) or {}
                pid = int(payload.get("project_id") or (job.get("project_id") if isinstance(job, dict) else job.project_id))
                ep = int(payload.get("episode_no") or (job.get("episode_id") if isinstance(job, dict) else getattr(job, "episode_id", 1)) or 1)
                return auto_orch.execute_persisted_auto_produce(pid, ep, job_id=jid, lease_epoch=epoch)
            if job_type == "season_batch":
                # M13 Phase 2 统一调度：多集长季批量生产通过持久化 Worker 队列异步执行，不再阻塞 API 线程
                from apps.api.routers import season as season_router
                payload = (job.get("payload") if isinstance(job, dict) else getattr(job, "payload", None)) or {}
                pid = int(payload.get("project_id") or (job.get("project_id") if isinstance(job, dict) else job.project_id))
                bid = int(payload.get("batch_id") or (job.get("batch_id") if isinstance(job, dict) else getattr(job, "batch_id", 0)) or 0)
                return season_router.execute_persisted_season_batch(pid, bid)
            # 其余队列项未携带真实业务 prompt/shot 负载，绝不允许用占位词扣真实付费额度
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
