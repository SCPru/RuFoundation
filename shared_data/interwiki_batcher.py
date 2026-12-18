import json
import logging
import threading
import time
from collections import OrderedDict
from itertools import islice
from multiprocessing.managers import BaseManager
from typing import NamedTuple

import requests


REQUESTS_PER_SECOND = 1
MAX_PENDING_REQUESTS = 256
MAX_BATCH_SIZE = 32
MAX_CACHED_PAGES = 8192
CACHE_TTL = 60 * 60
RETRY_DELAY = 60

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

    response = requests.post(
        'https://api.crom.avn.sh/graphql',
        data=json.dumps(queries),
        headers={
            'Content-Type': 'application/json',
            'Accept': 'application/json'
        },
        timeout=10
    )
    response.raise_for_status()
    base_result = response.json()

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


class InterwikiResult(NamedTuple):
    urls: tuple[str, ...] = ()
    sites: tuple[dict, ...] = ()
    pending: bool = False


def _parse_result(response):
    if response.get('errors'):
        raise ValueError('Crom returned GraphQL errors')
    data = response['data']
    sites = data['sites']
    if not isinstance(sites, list) or not sites:
        raise ValueError('Invalid site catalog')
    for site in sites:
        if 'type' not in site or not all(isinstance(site[key], str) for key in ('url', 'language', 'displayName')):
            raise ValueError('Invalid site')

    page = data['page']
    urls = set()
    if page is not None:
        urls.update(item['url'] for item in page['translations'])
        original = page.get('translationOf')
        if original:
            urls.add(original['url'])
            urls.update(item['url'] for item in original['translations'])
    if any(url and not isinstance(url, str) for url in urls):
        raise ValueError('Invalid translation URL')
    return tuple(sorted(url for url in urls if url)), tuple(sites)


class InterwikiBroker:
    """One cache and one Crom worker shared by all Gunicorn processes."""

    def __init__(self, fetch_batch):
        self._fetch_batch = fetch_batch
        self._lock = threading.Lock()
        self._pending = {}
        self._cache = OrderedDict()
        self._sites = ()
        self._retry_after = 0

    def query(self, url) -> InterwikiResult:
        with self._lock:
            now = time.monotonic()
            refresh_at, urls = self._cache.get(url, (0, None))
            if now >= max(refresh_at, self._retry_after) and len(self._pending) < MAX_PENDING_REQUESTS:
                self._pending[url] = None

            if urls is None:
                return InterwikiResult(pending=url in self._pending)
            self._cache.move_to_end(url)
            # Serve the last good result even while refreshing or if Crom is down.
            return InterwikiResult(urls, self._sites if urls else ())

    def _process_once(self):
        with self._lock:
            # Keep in-flight keys pending so concurrent lookups cannot enqueue them again.
            batch = list(islice(self._pending, MAX_BATCH_SIZE))
        if not batch:
            return

        try:
            responses = self._fetch_batch(batch)
        except Exception:
            with self._lock:
                self._retry_after = time.monotonic() + RETRY_DELAY
                self._pending.clear()
            logging.exception('InterWiki: Failed to process batch')
            return

        results = {}
        for url in batch:
            try:
                results[url] = _parse_result(responses[url])
            except (KeyError, TypeError, ValueError, AttributeError):
                logging.warning('InterWiki: Invalid Crom response for %s', url)

        now = time.monotonic()
        with self._lock:
            for url in batch:
                del self._pending[url]
                if url in results:
                    # The site catalog is common to all pages, not one copy per cache entry.
                    urls, self._sites = results[url]
                    self._cache[url] = (now + CACHE_TTL, urls)
                else:
                    _, urls = self._cache.get(url, (0, ()))
                    self._cache[url] = (now + RETRY_DELAY, urls)
                self._cache.move_to_end(url)
                if len(self._cache) > MAX_CACHED_PAGES:
                    self._cache.popitem(last=False)

    def _run(self):
        while True:
            try:
                self._process_once()
            except Exception:
                logging.exception('InterWiki: Unexpected batch worker failure')
            time.sleep(1 / REQUESTS_PER_SECOND)


def _start_broker():
    instance = InterwikiBroker(fetch_batch)
    threading.Thread(target=instance._run, daemon=True).start()
    return instance


class InterwikiManager(BaseManager):
    pass


InterwikiManager.register(
    'InterwikiBroker', _start_broker, exposed=('query',)
)


def query_interwiki(url):
    if broker is None:
        return InterwikiResult()
    try:
        return broker.query(url)
    except (OSError, EOFError):
        logging.exception('InterWiki: Broker unavailable')
        return InterwikiResult()


def init():
    global manager, broker

    manager = InterwikiManager()
    manager.start()
    broker = manager.InterwikiBroker()
