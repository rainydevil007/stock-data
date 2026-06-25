import logging
import sys

import yaml

from db import Database
from scheduler import Scheduler
from app import create_app


def main():
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s [%(levelname)s] %(name)s: %(message)s',
        handlers=[logging.StreamHandler(sys.stdout)],
    )

    with open('config.yaml', 'r', encoding='utf-8') as f:
        config = yaml.safe_load(f)

    db = Database(config['database']['path'])
    db.init_tables()

    scheduler = Scheduler(db, config)
    scheduler.start()

    app = create_app(db, scheduler, config)
    try:
        app.run(debug=True, host='127.0.0.1', port=5000)
    finally:
        scheduler.stop()


if __name__ == '__main__':
    main()
