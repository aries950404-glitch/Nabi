"""Private journal page data; HTTP responses remain non-cacheable.

Ordinary Room saves/deletes invalidate through signals. Bulk updates, bulk
creation and raw SQL must call invalidate_room_list after their commit.
"""
import logging
from uuid import uuid4

from redis.exceptions import ConnectionError as RedisConnectionError, TimeoutError as RedisTimeoutError

from django.core.cache import cache

PAGE_TTL = 60
KEY_PREFIX = 'room-list:v1'
logger = logging.getLogger(__name__)


class CacheUnavailable(Exception):
    """A cache read failed; the caller must bypass caching for this request."""


def _call(operation, function, *args, **kwargs):
    try:
        return function(*args, **kwargs)
    except (RedisConnectionError, RedisTimeoutError, OSError) as error:
        # Exception messages and traceback can include connection credentials.
        logger.warning('Journal cache %s failed (%s)', operation, type(error).__name__)
        raise CacheUnavailable from None


def _generation_key(owner_id):
    return f'{KEY_PREFIX}:user:{owner_id}:generation'


def _page_key(owner_id, version, local_date, page):
    return f'{KEY_PREFIX}:user:{owner_id}:{version}:{local_date.isoformat()}:page:{page}'


def get_room_list_version(owner_id):
    key = _generation_key(owner_id)
    try:
        version = _call('generation-read', cache.get, key)
        if version is None:
            _call('generation-add', cache.add, key, uuid4().hex, timeout=None)
            # Another reader or an invalidation can win initialization.
            version = _call('generation-read', cache.get, key)
        return version
    except CacheUnavailable:
        return None


def get_room_list_page(owner_id, version, local_date, page):
    return _call('page-read', cache.get, _page_key(owner_id, version, local_date, page))


def set_room_list_page(owner_id, version, local_date, page, payload):
    try:
        _call('page-write', cache.set, _page_key(owner_id, version, local_date, page), payload, timeout=PAGE_TTL)
        return True
    except CacheUnavailable:
        return False


def invalidate_room_list(owner_id):
    try:
        _call('invalidate', cache.set, _generation_key(owner_id), uuid4().hex, timeout=None)
        return True
    except CacheUnavailable:
        return False
