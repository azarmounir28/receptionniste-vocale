"""Internet calls that keep their connection open.

Opening a secure connection takes about one second on an ordinary line. A voice turn makes three or
four calls, so the same connection is used again instead of being opened each time.

It also remembers the internet address of each service. On a home line the address book (DNS) sometimes stops
answering for half a minute while everything else works: the last known address is then used again.
"""
import socket
import time
from concurrent.futures import ThreadPoolExecutor

import requests
from requests.adapters import HTTPAdapter

_session = requests.Session()
_session.mount("https://", HTTPAdapter(pool_connections=8, pool_maxsize=16))

FRESH, PATIENCE = 600, 2          # seconds: an address is trusted ten minutes; after that, two seconds to confirm it
_real_lookup, _known, _pool = socket.getaddrinfo, {}, ThreadPoolExecutor(max_workers=8)


def _lookup(host, port, *args, **kwargs):
    key = (host, port, args, tuple(sorted(kwargs.items())))
    when, answer = _known.get(key, (0, None))
    if answer and time.time() - when < FRESH:
        return answer
    try:
        found = _pool.submit(_real_lookup, host, port, *args, **kwargs).result(timeout=PATIENCE if answer else 15)
    except TimeoutError:
        if answer:
            return answer
        raise socket.gaierror(f"no address for {host} after 15 seconds") from None
    except OSError:
        if answer:
            return answer
        raise
    _known[key] = (time.time(), found)
    return found


socket.getaddrinfo = _lookup


def post(url, **kwargs):
    try:
        return _session.post(url, **kwargs)
    except requests.exceptions.ConnectTimeout:
        raise
    except requests.exceptions.ConnectionError:          # the other side had closed the idle connection
        return _session.post(url, **kwargs)
