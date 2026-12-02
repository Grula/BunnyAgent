from __future__ import annotations

import asyncio
import datetime
import logging
import os
import time as _time_module

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from bunnyagent.core.database import async_session_factory
from bunnyagent.core.timeutil import utcnow

logger = logging.getLogger(__name__)

_scheduler: SchedulerService | None = None


def get_scheduler() -> SchedulerService:
    global _scheduler
    if _scheduler is None:
        _scheduler = SchedulerService()
    return _scheduler


class SchedulerService:
    def __init__(self):
        self._scheduler = AsyncIOScheduler()
        self._global_event_queues: dict | None = None
        self._own_pid: int = os.getpid()

    def set_global_event_queues(self, queues: dict) -> None:
        """Inject reference to the app's global SSE event queues for Web notifications."""
        self._global_event_queues = queues

    async def _acquire_process_lock(self, lock_name: str, ttl_seconds: int = 60) -> bool:
        """Try to acquire a cross-process lock via the shared database.

        Prevents duplicate execution when multiple BunnyAgent server
        instances (e.g. desktop app + CLI server) share the same DB.

        Uses an atomic INSERT … ON CONFLICT to avoid race conditions.

        Returns True if the lock was acquired (or already held by
        this process), False if another live process holds it.
        """
        from sqlalchemy import text

        from bunnyagent.core.database import async_session_factory

        now = _time_module.time()
        key = f"_lock:{lock_name}"
        pid_prefix = f"{self._own_pid}:%"
        expiry = now - ttl_seconds
        value = f"{self._own_pid}:{now}"

        try:
            async with async_session_factory() as db:
                # Atomic upsert: only overwrite if WE hold the lock
                # or if the existing lock has expired.
                # app_settings.updated_at is NOT NULL — every raw write must set it.
                await db.execute(
                    text("""
                        INSERT INTO app_settings (key, value, updated_at)
                        VALUES (:key, :value, :updated_at)
                        ON CONFLICT(key) DO UPDATE SET
                            value = :value2,
                            updated_at = excluded.updated_at
                        WHERE app_settings.value LIKE :pid_prefix
                           OR CAST(
                                SUBSTR(app_settings.value, INSTR(app_settings.value, ':') + 1)
                              AS REAL) < :expiry
                    """),
                    {
                        "key": key,
                        "value": value,
                        "value2": value,
                        "updated_at": utcnow().isoformat(sep=" "),
                        "pid_prefix": pid_prefix,
                        "expiry": expiry,
                    },
                )
                await db.commit()

                # Verify we actually hold the lock
                result = await db.execute(
                    text("SELECT value FROM app_settings WHERE key = :key"),
                    {"key": key},
                )
                row = result.fetchone()
                if row and row[0] == value:
                    logger.debug("[Lock] Acquired '%s' for PID %d", lock_name, self._own_pid)
                    return True

                logger.debug(
                    "[Lock] '%s' held by another process, skipping",
                    lock_name,
                )
                return False
        except Exception as e:
            logger.warning("[Lock] Failed to acquire '%s': %s", lock_name, e)
            # On DB error, err on the side of allowing execution
            return True

    async def start(self):
        self._scheduler.start()

        # Start weekly memory quality decay job (Monday 03:00)
        self._start_memory_decay_job()

        # Start calendar jobs (iCal sync, morning brief, event reminders)
        self._start_calendar_jobs()

    async def shutdown(self):
        self._scheduler.shutdown(wait=False)
        logger.info("Scheduler stopped")

    # ---- Memory quality decay ----

    _MEMORY_DECAY_JOB_ID = "memory_quality_decay"

    def _start_memory_decay_job(self):
        """Register the weekly memory quality decay cron job (Mon 03:00)."""
        if not self._scheduler.running:
            return
        try:
            from apscheduler.triggers.cron import CronTrigger

            trigger = CronTrigger(day_of_week="mon", hour=3, minute=0, timezone=_get_local_tz())
            self._scheduler.add_job(
                _memory_quality_decay,
                trigger=trigger,
                id=self._MEMORY_DECAY_JOB_ID,
                replace_existing=True,
            )
            logger.info("Memory quality decay job scheduled (Mon 03:00)")
        except Exception as e:
            logger.warning("Failed to schedule memory decay job: %s", e)

    # ---- Calendar (iCal sync + morning brief + event reminders) ----

    _ICAL_SYNC_JOB_ID = "calendar_ical_sync"
    _MORNING_BRIEF_JOB_ID = "calendar_morning_brief"
    _EVENT_REMINDER_JOB_ID = "calendar_event_reminder"

    def _start_calendar_jobs(self):
        """Register calendar-related cron jobs."""
        if not self._scheduler.running:
            return
        try:
            from apscheduler.triggers.cron import CronTrigger

            tz = _get_local_tz()

            # 1. iCal sync — every 30 minutes
            self._scheduler.add_job(
                _calendar_ical_sync,
                CronTrigger(minute="*/30", timezone=tz),
                id=self._ICAL_SYNC_JOB_ID,
                replace_existing=True,
            )
            logger.info("[Calendar] iCal sync job scheduled (every 30 min)")

            # 2. Morning brief — daily at 08:00 (actual time from settings)
            self._scheduler.add_job(
                _calendar_morning_brief,
                CronTrigger(hour=8, minute=0, timezone=tz),
                id=self._MORNING_BRIEF_JOB_ID,
                replace_existing=True,
            )
            logger.info("[Calendar] Morning brief job scheduled (08:00)")

            # 3. Event reminders — every 5 minutes
            self._scheduler.add_job(
                _calendar_event_reminder,
                CronTrigger(minute="*/5", timezone=tz),
                id=self._EVENT_REMINDER_JOB_ID,
                replace_existing=True,
            )
            logger.info("[Calendar] Event reminder job scheduled (every 5 min)")

        except Exception as e:
            logger.warning("[Calendar] Failed to schedule calendar jobs: %s", e)

    def reschedule_morning_brief(self, time_str: str):
        """Update the morning brief schedule when user changes the time."""
        if not self._scheduler.running:
            return
        try:
            from apscheduler.triggers.cron import CronTrigger

            parts = time_str.strip().split(":")
            hour, minute = int(parts[0]), int(parts[1])
            tz = _get_local_tz()
            self._scheduler.add_job(
                _calendar_morning_brief,
                CronTrigger(hour=hour, minute=minute, timezone=tz),
                id=self._MORNING_BRIEF_JOB_ID,
                replace_existing=True,
            )
            logger.info("[Calendar] Morning brief rescheduled to %s", time_str)
        except Exception as e:
            logger.warning("[Calendar] Failed to reschedule morning brief: %s", e)

def _get_local_tz():
    try:
        import tzlocal

        return tzlocal.get_localzone()
    except Exception:
        from datetime import datetime

        return datetime.now().astimezone().tzinfo


async def _memory_quality_decay():
    """Weekly job: decay importance of unused memories, delete garbage.

    Rules:
    1. access_count=0 AND age > 30 days → importance -= 0.1 (min 0.3)
    2. importance < 0.2 AND age > 60 days → DELETE
    """
    import datetime

    from sqlalchemy import delete as sa_delete
    from sqlalchemy import select

    from bunnyagent.core.database import AgentMemory, async_session_factory

    logger.info("[MemoryDecay] Starting weekly quality decay...")
    now = utcnow()
    cutoff_30 = now - datetime.timedelta(days=30)
    cutoff_60 = now - datetime.timedelta(days=60)

    async with async_session_factory() as db:
        # Phase 1: Decay unused memories
        result = await db.execute(
            select(AgentMemory).where(
                AgentMemory.access_count == 0,
                AgentMemory.created_at < cutoff_30,
                AgentMemory.importance > 0.3,
            )
        )
        decayed = 0
        for mem in result.scalars().all():
            mem.importance = max(0.3, mem.importance - 0.1)
            decayed += 1
        await db.commit()

        # Phase 2: Delete garbage
        delete_result = await db.execute(
            sa_delete(AgentMemory).where(
                AgentMemory.importance < 0.2,
                AgentMemory.created_at < cutoff_60,
            )
        )
        deleted = delete_result.rowcount
        await db.commit()

    logger.info("[MemoryDecay] Complete: decayed=%d, deleted=%d", decayed, deleted)


# ---------------------------------------------------------------------------
# Calendar jobs
# ---------------------------------------------------------------------------


async def _calendar_ical_sync():
    """Sync all enabled iCal sources every 30 minutes."""
    # Prevent duplicate sync across multiple server instances
    sched = get_scheduler()
    if not await sched._acquire_process_lock("ical_sync", ttl_seconds=120):
        return

    from sqlalchemy import select

    from bunnyagent.core.calendar.ical_sync import sync_all_sources
    from bunnyagent.core.database import CalendarIcalSource

    try:
        async with async_session_factory() as db:
            result = await db.execute(
                select(CalendarIcalSource).where(CalendarIcalSource.enabled.is_(True))
            )
            sources = list(result.scalars().all())
            if not sources:
                return

            stats = await sync_all_sources(db)
            if stats["synced"] > 0 or stats["errors"]:
                logger.info(
                    "[Calendar] iCal sync: %d events, %d errors",
                    stats["synced"],
                    len(stats["errors"]),
                )
    except Exception as e:
        logger.error("[Calendar] iCal sync job failed: %s", e)


async def _calendar_morning_brief():
    """Generate and push a daily morning brief (events + tasks + free time)."""
    # Prevent duplicate execution across multiple server instances
    sched = get_scheduler()
    if not await sched._acquire_process_lock("morning_brief", ttl_seconds=300):
        return


    from bunnyagent.core.calendar.store import get_today_overview, load_calendar_settings

    try:
        async with async_session_factory() as db:
            # Check if morning brief is enabled
            cfg = await load_calendar_settings(db)
            if not cfg.get("morning_brief_enabled"):
                return

            # Get today's overview
            overview = await get_today_overview(db, user_id=1)

            if overview["timed_events"] == 0 and not overview["due_tasks"]:
                logger.info("[Calendar] Morning brief: nothing scheduled today, skipping")
                return

            # Build brief text
            lines = [f"📅 Today's Morning Brief ({overview['date']})\n"]
            lines.append(f"📊 {overview['summary']}\n")

            timed = [e for e in overview["events"] if not e.get("all_day")]
            all_day = [e for e in overview["events"] if e.get("all_day")]

            if timed:
                lines.append("🕐 Schedule:")
                for e in timed:
                    time_str = ""
                    if e["start_time"]:
                        try:
                            dt = datetime.datetime.fromisoformat(e["start_time"])
                            time_str = f"{dt.strftime('%H:%M')}"
                            if e.get("end_time"):
                                dt2 = datetime.datetime.fromisoformat(e["end_time"])
                                time_str += f"-{dt2.strftime('%H:%M')}"
                        except Exception:
                            pass
                    loc = f" 📍{e['location']}" if e.get("location") else ""
                    lines.append(f"  {time_str} {e['title']}{loc}")
                lines.append("")

            if all_day:
                lines.append("📌 All-day / due:")
                for e in all_day:
                    lines.append(f"  {e['title']}")
                lines.append("")

            if overview["free_slots"]:
                lines.append("🟢 Free slots:")
                for slot in overview["free_slots"]:
                    try:
                        s = datetime.datetime.fromisoformat(slot["start"])
                        en = datetime.datetime.fromisoformat(slot["end"])
                        dur = slot.get("duration_min", 0)
                        hours = dur // 60
                        mins = dur % 60
                        dur_str = f"{hours}h{mins}m" if hours else f"{mins}m"
                        lines.append(f"  {s.strftime('%H:%M')}-{en.strftime('%H:%M')} ({dur_str})")
                    except Exception:
                        pass

            brief_text = "\n".join(lines)

            # Push via Bark/ntfy
            try:
                from bunnyagent.core.push import PushNotification

                await PushNotification.send("📅 Morning Brief", brief_text[:1500], category="schedule_brief")
            except Exception as e:
                logger.warning("[Calendar] Morning brief push failed: %s", e)

    except Exception as e:
        logger.error("[Calendar] Morning brief job failed: %s", e)


# Track which task deadlines have been sent a reminder (in-memory, survives scheduler lifetime)
_task_reminded: set[int] = set()


_calendar_reminder_running = False  # Module-level sentinel to prevent duplicate execution


async def _calendar_event_reminder():
    """Check for events and task deadlines that need reminders (every 5 minutes).

    Sends notifications via:
      1. Bark/ntfy push
      2. Web (global SSE queue → frontend toast)
    """
    global _calendar_reminder_running
    if _calendar_reminder_running:
        logger.warning("[Calendar] Reminder job already running, skipping duplicate")
        return
    _calendar_reminder_running = True
    try:
        await _calendar_event_reminder_impl()
    finally:
        _calendar_reminder_running = False


async def _calendar_event_reminder_impl():
    """Actual reminder logic, extracted for re-entrancy guard."""
    # Prevent duplicate execution across multiple server instances
    sched = get_scheduler()
    if not await sched._acquire_process_lock("event_reminder", ttl_seconds=60):
        return
    import datetime

    from sqlalchemy import select

    from bunnyagent.core.calendar.store import load_calendar_settings
    from bunnyagent.core.database import CalendarEvent, Task

    try:
        async with async_session_factory() as db:
            cfg = await load_calendar_settings(db)
            if not cfg.get("event_reminder_enabled", True):
                return

            now = utcnow()
            check_until = now + datetime.timedelta(minutes=30)

            # ── 1. CalendarEvent reminders ──
            result = await db.execute(
                select(CalendarEvent).where(
                    CalendarEvent.reminder_sent == False,  # noqa: E712
                    CalendarEvent.reminder_minutes > 0,
                    CalendarEvent.start_time > now,
                    CalendarEvent.start_time <= check_until,
                )
            )
            cal_events = list(result.scalars().all())

            # ── 2. Task deadline reminders ──
            from bunnyagent.core.task.status import OPEN_TASK_STATUSES

            task_result = await db.execute(
                select(Task).where(
                    Task.deadline.isnot(None),
                    Task.deadline > now,
                    Task.deadline <= check_until,
                    Task.status.in_(OPEN_TASK_STATUSES),
                )
            )
            tasks = list(task_result.scalars().all())

            if not cal_events and not tasks:
                return

            # Build list of (kind, id, text, time_str, title)
            reminders: list[tuple[str, str, str, str, str]] = []

            for event in cal_events:
                should_remind_at = event.start_time - datetime.timedelta(minutes=event.reminder_minutes)
                if now < should_remind_at:
                    continue
                time_str = event.start_time.strftime("%H:%M")
                text = f"⏰ Starting soon: {event.title}\n⏱️ {time_str}"
                if event.location:
                    text += f"\n📍 {event.location}"
                reminders.append(("event", str(event.id), text, time_str, event.title))
                event.reminder_sent = True

            for task in tasks:
                tid = task.id if isinstance(task.id, int) else 0
                if tid and tid in _task_reminded:
                    continue
                should_remind_at = task.deadline - datetime.timedelta(minutes=15)
                if now < should_remind_at:
                    continue
                time_str = task.deadline.strftime("%H:%M")
                text = f"⏰ Task due: {task.title}\n⏱️ {time_str}"
                if task.project:
                    text += f"\n📁 {task.project}"
                reminders.append(("task", str(task.id), text, time_str, task.title))
                if tid:
                    _task_reminded.add(tid)

            if not reminders:
                return

            # ── 3. Push notifications ──
            for kind, item_id, text, time_str, title in reminders:
                # 3a. Bark/ntfy push
                try:
                    from bunnyagent.core.push import PushNotification

                    await PushNotification.send(title or "⏰ Reminder", text[:800], category="reminder")
                except Exception:
                    pass

                # 3b. Web notification (global SSE)
                try:
                    sched = get_scheduler()
                    queues = getattr(sched, "_global_event_queues", None)
                    if queues:
                        from bunnyagent.core.event import AgentEvent, EventType

                        event = AgentEvent(
                            type=EventType.NOTIFICATION,
                            data={
                                "kind": kind,
                                "id": item_id,
                                "title": title,
                                "time": time_str,
                                "text": text,
                            },
                        )
                        dead_queues: list[str] = []
                        for qid, (q, _ts) in list(queues.items()):
                            try:
                                q.put_nowait(event)
                            except asyncio.QueueFull:
                                dead_queues.append(qid)
                        for qid in dead_queues:
                            queues.pop(qid, None)
                except Exception:
                    pass

            await db.commit()
            ev_count = sum(1 for r in reminders if r[0] == "event")
            tk_count = sum(1 for r in reminders if r[0] == "task")
            logger.info("[Calendar] Sent %d reminders (%d events, %d tasks)", len(reminders), ev_count, tk_count)

    except Exception as e:
        logger.error("[Calendar] Event reminder job failed: %s", e)
