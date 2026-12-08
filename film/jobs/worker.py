"""Worker 循环（M13：claim → 执行 → complete/fail，门禁阻塞任务走 wait_human）。"""


class JobError(Exception):
    """任务执行失败（携带失败分类，供重试判定）。"""

    def __init__(self, error_class, error_code=None, message=""):
        super().__init__(message)
        self.error_class = error_class
        self.error_code = error_code


class JobCancelled(Exception):
    """任务在执行过程中被外部取消，Worker 保持其 cancelled 终态而不覆写为 completed/failed。"""


def _job_id(job):
    return job["id"] if isinstance(job, dict) else job.id


def _job_epoch(job):
    return job["lease_epoch"] if isinstance(job, dict) else job.lease_epoch


class Worker:
    """队列消费者：领取任务，执行 handler，按结果 complete/fail。

    handler(job) 返回 dict 视为 checkpoint，或返回 None；抛 JobError 走分类失败。
    """

    def __init__(self, queue, heartbeat_sec=20):
        self.queue = queue
        self.heartbeat_sec = heartbeat_sec

    def run_once(self, handler, now=0):
        import threading
        import time as _t
        job = self.queue.claim(now)
        if job is None:
            return None
        jid, epoch = _job_id(job), _job_epoch(job)
        stop_hb = threading.Event()
        hb_thread = None
        if self.heartbeat_sec and float(self.heartbeat_sec) > 0 and hasattr(self.queue, "heartbeat"):
            interval = max(0.05, float(self.heartbeat_sec))
            use_real_clock = (now > 1000000000)

            def _hb_loop():
                t_start = _t.time()
                while not stop_hb.wait(interval):
                    hb_now = int(_t.time()) if use_real_clock else int(now + (_t.time() - t_start))
                    try:
                        self.queue.heartbeat(jid, epoch, hb_now)
                    except Exception:  # noqa: BLE001
                        # 租约已被新 worker 抢占或任务已结束，立刻退出心跳线程
                        break

            hb_thread = threading.Thread(target=_hb_loop, daemon=True)
            hb_thread.start()
        try:
            result = handler(job)
            checkpoint = result if isinstance(result, dict) else None
            self.queue.complete(jid, epoch, checkpoint)
        except JobCancelled:
            pass
        except JobError as e:
            self.queue.fail(jid, epoch, e.error_class, e.error_code)
        except Exception as e:  # noqa: BLE001
            try:
                self.queue.fail(jid, epoch, "system", str(e)[:64])
            except Exception:  # noqa: BLE001
                pass
        finally:
            stop_hb.set()
            if hb_thread is not None:
                hb_thread.join(timeout=1.0)
        return job

    def run_until_empty(self, handler, now=0, max_jobs=1000):
        done = 0
        for _ in range(max_jobs):
            if self.run_once(handler, now) is None:
                break
            done += 1
        return done
