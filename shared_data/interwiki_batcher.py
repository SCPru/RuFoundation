import json
import logging
import math
import queue
import threading
import time
from multiprocessing.managers import BaseManager

import requests


REQUESTS_PER_SECOND = 1
MAX_PENDING_REQUESTS = 256

manager = None
broker = None


def _is_unknown_site_type(error, sites):
    if not error.get('message', '').startswith('Enum "SiteType" cannot represent value:'):
        return False
    path = error.get('path')
    if not isinstance(path, list) or len(path) != 3:
        return False
    field, index, subfield = path
    if field != 'sites' or subfield != 'type' or type(index) is not int:
        return False
    if not isinstance(sites, list) or not 0 <= index < len(sites):
        return False

    # Crom can return a usable catalog entry even when its type is unknown.
    site = sites[index]
    return (isinstance(site, dict) and 'type' in site and site['type'] is None
            and all(site.get(key) for key in ('language', 'url', 'displayName')))


def fetch_batch(urls):
    urls = list(urls)

    queries = [{
        'query': """
        query {
            sites {
                language
                url
                type
                displayName
            }
        }
        """
    }]

    for url in urls:
        queries.append({
            'query': """
            query InterwikiQuery($url: URL!) {
              page(url: $url) {
                translations {
                  url
                }
                translationOf {
                  url
                  translations {
                    url
                  }
                }
              }
            }
            """,
            'variables': {
                'url': url
            }
        })

    base_result = requests.post(
        'https://api.crom.avn.sh/graphql',
        data=json.dumps(queries),
        headers={
            'Content-Type': 'application/json',
            'Accept': 'application/json'
        },
        timeout=10
    ).json()

    sites_response = base_result[0]
    sites_data = sites_response.get('data')
    sites = sites_data.get('sites') if isinstance(sites_data, dict) else None
    sites_errors = [error for error in sites_response.get('errors', [])
                    if not _is_unknown_site_type(error, sites)]
    response_by_url = dict()
    for i, url in enumerate(urls):
        page_response = dict(base_result[i+1])
        # see if we need to merge either data or errors
        if sites_errors:
            page_response['errors'] = (page_response.get('errors') or []) + sites_errors
        if isinstance(sites_data, dict):
            page_response['data'] = {**(page_response.get('data') or {}), **sites_data}
        response_by_url[url] = page_response

    return response_by_url


class _Waiter:
    def __init__(self, deadline):
        self.deadline = deadline
        self.active = True
        self.reply = queue.Queue(maxsize=1)


class InterwikiBroker:
    def __init__(self, fetch_batch, interval=1.0, max_pending=256):
        self._fetch_batch = fetch_batch
        self._interval = interval
        self._max_pending = max_pending
        self._lock = threading.Lock()
        self._pending = {}
        self._active_count = 0
        threading.Thread(target=self._run, daemon=True).start()

    def query(self, url, timeout=10):
        if not math.isfinite(timeout) or timeout <= 0:
            raise ValueError('InterWiki timeout must be finite and positive')

        waiter = _Waiter(time.monotonic() + timeout)
        with self._lock:
            if self._active_count >= self._max_pending:
                raise RuntimeError('InterWiki: too many pending requests')
            self._pending.setdefault(url, []).append(waiter)
            self._active_count += 1

        try:
            remaining = max(0, waiter.deadline - time.monotonic())
            try:
                return waiter.reply.get(timeout=remaining)
            except queue.Empty:
                raise RuntimeError(
                    'InterWiki: unable to fetch translations in %.2f seconds' % timeout
                ) from None
        finally:
            with self._lock:
                waiter.active = False
                self._active_count -= 1
                queued = self._pending.get(url)
                if queued is not None:
                    # A batch may have taken this waiter already, while a
                    # new batch for the same URL is being queued.
                    try:
                        queued.remove(waiter)
                    except ValueError:
                        pass
                    if not queued:
                        del self._pending[url]

    def _process_once(self):
        with self._lock:
            batch, self._pending = self._pending, {}

        if not batch:
            return

        logging.info('InterWiki Batch: %s', list(batch))
        try:
            responses = self._fetch_batch(batch.keys())
        except Exception as exc:
            logging.exception('InterWiki: Failed to process batch')
            error = {'data': None, 'errors': [{'message': str(exc)}]}
            responses = {url: error for url in batch}

        with self._lock:
            for url, waiters in batch.items():
                result = responses.get(url, {
                    'data': None,
                    'errors': [{'message': 'Missing response for requested URL'}],
                })
                for waiter in waiters:
                    if waiter.active and time.monotonic() < waiter.deadline:
                        waiter.reply.put_nowait(result)
        # Drop batch/responses before sleeping. Late responses are discarded.

    def _run(self):
        while True:
            try:
                self._process_once()
            except Exception:
                logging.exception('InterWiki: Unexpected batch worker failure')
            time.sleep(self._interval)


class InterwikiManager(BaseManager):
    pass


InterwikiManager.register(
    'InterwikiBroker', InterwikiBroker, exposed=('query',)
)


def query_interwiki(url, timeout=10):
    result = broker.query(url, timeout)
    errors = result.get('errors', [])
    if errors:
        raise RuntimeError('InterWiki: Error: %s' % errors[0]['message'])
    return result['data']


def init():
    global manager, broker

    manager = InterwikiManager()
    manager.start()
    broker = manager.InterwikiBroker(
        fetch_batch,
        interval=1 / REQUESTS_PER_SECOND,
        max_pending=MAX_PENDING_REQUESTS,
    )
