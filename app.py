from flask import Flask, render_template, request, jsonify, current_app

from datetime import date

from db import Database
from scheduler import Scheduler
from tdx import check_tdx_available, fetch_daily_kline, fetch_min5_kline
from agent.models import AgentModels
from agent.manager import AgentManager


PAGE_TITLES = {
    'indexes': '重要指数',
    'sectors': '重要板块',
    'stocks': '重要股票',
}


def create_app(db: Database, scheduler: Scheduler, config: dict) -> Flask:
    app = Flask(__name__)
    app.config['SECRET_KEY'] = 'stock-data-local-dev'
    app.config['db'] = db
    app.config['scheduler'] = scheduler
    app.config['stock_config'] = config
    app.config['agent_models'] = AgentModels(db)
    app.config['agent_manager'] = (AgentManager(AgentModels(db), config, db)
                                    if config.get('llm', {}).get('api_key') else None)

    # ── Page routes ──────────────────────────────────────────────

    @app.route('/')
    def dashboard():
        db = current_app.config['db']
        scheduler = current_app.config['scheduler']
        cfg = current_app.config['stock_config']
        tdx_avail = check_tdx_available(cfg['tdx']['data_path'])
        sync_times = db.get_latest_sync_times()
        return render_template('dashboard.html',
                               tdx_available=tdx_avail,
                               db_size=db.get_db_file_size(),
                               latest_daily=sync_times['latest_daily'],
                               latest_min5=sync_times['latest_min5'],
                               counts=db.get_code_counts(),
                               failures=scheduler.get_failure_counts())

    @app.route('/indexes')
    def manage_indexes():
        db = current_app.config['db']
        codes = db.get_codes('indexes')
        return render_template('index_list.html',
                               title=PAGE_TITLES['indexes'], table='indexes',
                               codes=codes, initialized_codes=_initialized_set(db))

    @app.route('/sectors')
    def manage_sectors():
        db = current_app.config['db']
        codes = db.get_codes('sectors')
        return render_template('index_list.html',
                               title=PAGE_TITLES['sectors'], table='sectors',
                               codes=codes, initialized_codes=_initialized_set(db))

    @app.route('/stocks')
    def manage_stocks():
        db = current_app.config['db']
        codes = db.get_codes('stocks')
        return render_template('index_list.html',
                               title=PAGE_TITLES['stocks'], table='stocks',
                               codes=codes, initialized_codes=_initialized_set(db))

    @app.route('/data')
    def data_view():
        db = current_app.config['db']
        return render_template('data_view.html', codes=db.get_all_codes())

    # ── API routes ───────────────────────────────────────────────

    TABLE_MAP = Database.TABLE_MAP

    @app.route('/api/<table>/add', methods=['POST'])
    def api_add_code(table):
        if table not in TABLE_MAP:
            return 'Invalid table', 404
        code = request.form.get('code', '').strip()
        name = request.form.get('name', '').strip()
        if not code or not name:
            return 'Code and name required', 400
        db = current_app.config['db']
        db.add_code(table, code, name)
        return render_template('_code_row.html', table=table, code=code, name=name,
                               initialized_codes=_initialized_set(db))

    @app.route('/api/<table>/<code>', methods=['DELETE'])
    def api_delete_code(table, code):
        if table not in TABLE_MAP:
            return 'Invalid table', 404
        db = current_app.config['db']
        db.delete_code(table, code)
        return ''

    @app.route('/api/<table>/<code>/rename', methods=['PUT'])
    def api_rename_code(table, code):
        if table not in TABLE_MAP:
            return 'Invalid table', 404
        name = request.form.get('name', '').strip()
        if not name:
            return 'Name required', 400
        db = current_app.config['db']
        db.update_name(table, code, name)
        return name

    @app.route('/api/<table>/<code>/init', methods=['POST'])
    def api_init_data(table, code):
        if table not in TABLE_MAP:
            return 'Invalid table', 404
        db = current_app.config['db']
        cfg = current_app.config['stock_config']
        try:
            daily = fetch_daily_kline(code, cfg['tencent']['fqkline_url'], count=200)
            if daily:
                db.insert_daily_klines(daily)
            min5 = fetch_min5_kline(code, cfg['tencent']['kline_url'], count=200)
            if min5:
                db.insert_min5_klines(min5)
        except Exception as e:
            return f'初始化失败: {e}', 500
        return f'初始化完成: {len(daily)} 条日线, {len(min5)} 条五分钟线'

    @app.route('/api/kline/<code>')
    def api_get_kline(code):
        db = current_app.config['db']
        period = request.args.get('period', 'daily')
        limit = int(request.args.get('limit', 200))
        if period == 'min5':
            rows = db.get_min5_klines(code, limit)
            data = [{'date': r['trade_time'], 'open': r['open'], 'close': r['close'],
                     'high': r['high'], 'low': r['low'], 'volume': r['volume']}
                    for r in rows]
        else:
            rows = db.get_daily_klines(code, limit)
            data = [{'date': r['trade_date'], 'open': r['open'], 'close': r['close'],
                     'high': r['high'], 'low': r['low'], 'volume': r['volume']}
                    for r in rows]
