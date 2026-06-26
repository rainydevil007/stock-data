import logging
import random
import time as _time
from datetime import datetime, time

import exchange_calendars as xcals
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from tdx import fetch_daily_kline, fetch_min5_kline, TDXConnectionError, TDXDataError
from concurrent.futures import ThreadPoolExecutor
from agent.models import AgentModels
from agent.manager import AgentManager

logger = logging.getLogger(__name__)


class Scheduler:
    def __init__(self, db, config: dict):
        self.db = db
        self.config = config
        self._scheduler = BackgroundScheduler()
        self.failure_counts = {'daily': 0, 'min5': 0}
        self._agent_manager = None
        self._executor = ThreadPoolExecutor(max_workers=2)
        if config.get('llm', {}).get('api_key'):
            try:
                from agent.models import AgentModels
                from agent.manager import AgentManager
                self._agent_manager = AgentManager(AgentModels(db), config, db)
            except ImportError:
                logger.warning("Agent modules not available, skipping agent manager")

    # ── Trading day ──────────────────────────────────────────────

    def is_trading_day(self) -> bool:
        xshg = xcals.get_calendar('XSHG')
        return xshg.is_session(datetime.now().strftime('%Y-%m-%d'))

    def _in_min5_window(self) -> bool:
        now = datetime.now()
        sched_cfg = self.config['scheduler']
        start_h, start_m = map(int, sched_cfg['min5_start'].split(':'))
        end_h, end_m = map(int, sched_cfg['min5_end'].split(':'))
        current = time(now.hour, now.minute)
        return time(start_h, start_m) <= current <= time(end_h, end_m)

    # ── Sync logic ───────────────────────────────────────────────

    def sync_daily(self):
        self.failure_counts['daily'] = 0

        if not self.is_trading_day():
            logger.info("Not a trading day, skipping daily sync")
            return

        logger.info("Starting daily sync")
        codes = self.db.get_all_codes()
        retry_config = self.config['retry']
        total_new = 0

        for item in codes:
            code = item['code']
            try:
                existing_dates = self.db.get_existing_daily_dates(code)
                klines = fetch_daily_kline(
                    code,
                    self.config['tencent']['fqkline_url'],
                    count=5,
                    max_attempts=retry_config['max_attempts'],
                    intervals=retry_config['intervals'],
                )
                new_rows = [k for k in klines if k['trade_date'] not in existing_dates]
                if new_rows:
                    self.db.insert_daily_klines(new_rows)
                    total_new += len(new_rows)
            except (TDXConnectionError, TDXDataError) as e:
                logger.error(f"Daily sync failed for {code}: {e}")
                self.failure_counts['daily'] += 1

        logger.info(f"Daily sync complete. New rows: {total_new}")
        if self._agent_manager:
            logger.info("Triggering agent daily analysis")
            self._agent_manager.on_daily_sync()

    def sync_min5(self):
        self.failure_counts['min5'] = 0  # reset each run

        if not self.is_trading_day():
            logger.info("Not a trading day, skipping min5 sync")
            return
        if not self._in_min5_window():
            logger.info("Outside trading hours, skipping min5 sync")
            return

        logger.info("Starting min5 sync")
        codes = self.db.get_all_codes()
        retry_config = self.config['retry']
        total_new = 0

        for item in codes:
            code = item['code']
            try:
                klines = fetch_min5_kline(
                    code,
                    self.config['tencent']['kline_url'],
                    count=50,
                    max_attempts=retry_config['max_attempts'],
                    intervals=retry_config['intervals'],
                )
                if klines:
                    inserted = self.db.insert_min5_klines(klines)
                    total_new += inserted
                # Small random delay to avoid triggering rate limits
                _time.sleep(random.uniform(0.3, 0.8))
            except (TDXConnectionError, TDXDataError) as e:
                logger.error(f"Min5 sync failed for {code}: {e}")
                self.failure_counts['min5'] += 1

        logger.info(f"Min5 sync complete. New rows: {total_new}")
        if self._agent_manager:
            self._agent_manager.on_min5_sync()

    def sync_daily_summary(self):
        if not self.is_trading_day():
            logger.info("Not a trading day, skipping daily summary")
            return
        if self._agent_manager:
            logger.info("Starting agent daily summary")
            self._agent_manager.on_daily_summary()

    # ── Lifecycle ────────────────────────────────────────────────

    def start(self):
        sched_cfg = self.config['scheduler']

        # Daily sync at configured time
        daily_h, daily_m = sched_cfg['daily_sync_time'].split(':')
        self._scheduler.add_job(
            self.sync_daily,
            CronTrigger(hour=int(daily_h), minute=int(daily_m)),
            id='daily_sync',
            name='Daily K-line sync',
            misfire_grace_time=600,
        )

        # 5-min sync every N minutes during market hours
        interval = sched_cfg['min5_interval']
        self._scheduler.add_job(
            self.sync_min5,
            IntervalTrigger(minutes=interval),
            id='min5_sync',
            name='5-min K-line sync',
            misfire_grace_time=60,
        )

        # Daily summary at 16:01
        self._scheduler.add_job(
            self.sync_daily_summary,
            CronTrigger(hour=16, minute=1),
            id='daily_summary',
            name='Agent daily trade summary',
            misfire_grace_time=300,
        )

        self._scheduler.start()
        logger.info("Scheduler started")

    def stop(self):
        self._scheduler.shutdown(wait=False)
        logger.info("Scheduler stopped")

    # ── Status ───────────────────────────────────────────────────

    def get_failure_counts(self) -> dict:
        return dict(self.failure_counts)

    def get_status(self) -> dict:
        return {
            'failure_counts': self.get_failure_counts(),
            'jobs': [
                {'id': j.id, 'name': j.name, 'next_run': str(j.next_run_time)}
                for j in self._scheduler.get_jobs()
            ],
        }
