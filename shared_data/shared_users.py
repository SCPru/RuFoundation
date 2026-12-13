import json
import logging
import multiprocessing
import threading
import time

from renderer.utils import render_user_to_json
from web import threadvars
from web.models.users import User


BACKGROUND_RELOAD_DELAY = 60 * 15


# These default values are used in dev server.
# When running via multiprocessing, this should be replaced with Manager by calling init() before forking.
state = None
lock = None


def background_reload():
    global state

    while True:
        try:
            with threadvars.context():
                logging.info('Shared worker (%s): Reloading users', threading.current_thread().ident)
                state['all_users_json'] = json.dumps([
                    render_user_to_json(user)
                    for user in User.objects.prefetch_related(
                        'roles',
                        'roles__permissions',
                        'roles__restrictions',
                    ).iterator(chunk_size=500)
                ])
                logging.info('Shared worker (%s): Finished reloading users', threading.current_thread().ident)
            time.sleep(BACKGROUND_RELOAD_DELAY)
        except Exception as e:
            logging.error('Shared worker (%s): Failed to background-reload users', threading.current_thread().ident, exc_info=e)
            time.sleep(BACKGROUND_RELOAD_DELAY / 2)


def get_all_users_json():
    global state
    return state.get('all_users_json', '')


def init():
    global state, lock

    manager = multiprocessing.Manager()
    state = manager.dict()
    lock = manager.RLock()

    t = threading.Thread(target=background_reload, daemon=True)
    t.start()
