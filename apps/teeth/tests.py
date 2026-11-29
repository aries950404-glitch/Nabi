from datetime import date
from html.parser import HTMLParser
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase, SimpleTestCase, override_settings
from django.core.cache import cache
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from .models import Room


# Every cache test owns its own in-memory cache; it never clears shared Redis.
ROOM_TEST_CACHES = {'default': {
    'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
    'LOCATION': 'room-list-unit-tests',
}}


@override_settings(CACHES=ROOM_TEST_CACHES)
class CacheTestCase(TestCase):
    def setUp(self):
        super().setUp()
        cache.clear()


class CoverLinkParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "a" and "hero-start" in attrs.get("class", "").split():
            self.links.append(attrs.get("href"))


class HomePrivacyTests(CacheTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.alice = get_user_model().objects.create_user(username="Alice")
        cls.bob = get_user_model().objects.create_user(username="Bob")
        cls.alpha = Room.objects.create(
            owner=cls.alice, name="Alpha", code="alpha",
            next_visit_date=date(2027, 1, 10),
        )
        cls.beta = Room.objects.create(
            owner=cls.bob, name="Beta", code="beta",
            next_visit_date=date(2027, 2, 10),
        )

    def test_anonymous_home_is_public_without_journal_queries(self):
        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(reverse("teeth:room-list"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.context["rooms"]), [])
        self.assertContains(response, "Smile Journey")
        self.assertNotContains(response, "Alpha")
        self.assertNotContains(response, "Beta")
        self.assertFalse(any(Room._meta.db_table in q["sql"] for q in queries))

    def test_home_lists_only_current_users_journals(self):
        for user, owned, other in (
            (self.alice, self.alpha, self.beta),
            (self.bob, self.beta, self.alpha),
        ):
            with self.subTest(user=user.username):
                self.client.force_login(user)
                response = self.client.get(reverse("teeth:room-list"))
                self.assertEqual(list(response.context["rooms"]), [])
                self.assertNotContains(response, owned.name)
                self.assertNotContains(response, other.name)
                self.assertContains(response, 'data-kind="rooms"')
                self.assertContains(response, reverse("teeth:rooms-api"))
                data = self.client.get(reverse("teeth:rooms-api")).json()
                self.assertEqual([r["id"] for r in data["results"]], [owned.pk])

    def test_other_users_private_pages_remain_unavailable(self):
        self.client.force_login(self.alice)
        for route in ("teeth:room-detail", "teeth:next-visit-edit"):
            with self.subTest(route=route):
                self.assertEqual(self.client.get(reverse(route, args=[self.beta.pk])).status_code, 404)
        response = self.client.post(
            reverse("teeth:next-visit-edit", args=[self.beta.pk]),
            {"next_visit_date": "2028-01-01"},
        )
        self.assertEqual(response.status_code, 404)
        self.beta.refresh_from_db()
        self.assertEqual(self.beta.next_visit_date, date(2027, 2, 10))

    def test_anonymous_private_pages_still_require_login(self):
        detail = reverse("teeth:room-detail", args=[self.alpha.pk])
        edit = reverse("teeth:next-visit-edit", args=[self.alpha.pk])
        for route in (detail, edit, reverse("teeth:room-create")):
            with self.subTest(route=route):
                self.assertRedirects(
                    self.client.get(route),
                    reverse("account_login") + "?next=" + route,
                    fetch_redirect_response=False,
                )
        self.assertRedirects(
            self.client.post(edit, {"next_visit_date": "2028-01-01"}),
            reverse("account_login") + "?next=" + edit,
            fetch_redirect_response=False,
        )
        self.alpha.refresh_from_db()
        self.assertEqual(self.alpha.next_visit_date, date(2027, 1, 10))


class CoverNavigationTests(CacheTestCase):
    def cover_destination(self):
        response = self.client.get(reverse("teeth:room-list"))
        self.assertEqual(response.status_code, 200)
        parser = CoverLinkParser()
        parser.feed(response.content.decode())
        self.assertEqual(len(parser.links), 1)
        return parser.links[0]

    def test_anonymous_start_opens_login(self):
        destination = self.cover_destination()
        self.assertEqual(destination, reverse("account_login"))
        self.assertEqual(self.client.get(destination).status_code, 200)

    def test_authenticated_start_opens_journal_creation(self):
        user = get_user_model().objects.create_user(username="journal-writer")
        self.client.force_login(user)
        destination = self.cover_destination()
        self.assertEqual(destination, reverse("teeth:room-create"))
        self.assertEqual(self.client.get(destination).status_code, 200)


class ListAPITests(CacheTestCase):
    @classmethod
    def setUpTestData(cls):
        from .models import Game
        cls.alice = get_user_model().objects.create_user(username='api-alice')
        cls.bob = get_user_model().objects.create_user(username='api-bob')
        cls.room = Room.objects.create(owner=cls.alice, name='Alice journal', code='api-a')
        cls.other = Room.objects.create(owner=cls.bob, name='Bob journal', code='api-b')
        cls.entry = Game.objects.create(room=cls.room, date=date(2026, 11, 23), adjustment='調整', notes='<script>bad()</script>')
        Game.objects.create(room=cls.other, date=date(2026, 11, 23), adjustment='private')

    def endpoints(self):
        return [reverse('teeth:rooms-api'), reverse('teeth:entries-api', args=[self.room.pk])]

    def test_authentication_and_methods(self):
        for url in self.endpoints():
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 401)
                self.assertEqual(response.json()['error']['code'], 'authentication_required')
                self.assertEqual(response.json()['login_url'], reverse('account_login'))
                self.client.force_login(self.alice)
                response = self.client.post(url)
                self.assertEqual(response.status_code, 405)
                self.assertEqual(response.json()['error']['code'], 'method_not_allowed')
                self.client.logout()

    def test_owner_scoping_and_payload(self):
        self.client.force_login(self.alice)
        data = self.client.get(self.endpoints()[0]).json()
        self.assertEqual(data['total_count'], 1)
        room = data['results'][0]
        self.assertEqual(room['name'], 'Alice journal')
        self.assertIsNone(room['start_date'])
        self.assertIsNone(room['days_until_visit'])
        self.assertEqual(room['progress'], 0)
        self.assertEqual(room['detail_url'], reverse('teeth:room-detail', args=[self.room.pk]))
        self.assertEqual(room['next_visit_edit_url'], reverse('teeth:next-visit-edit', args=[self.room.pk]))
        entry = self.client.get(self.endpoints()[1]).json()['results'][0]
        self.assertEqual(entry['date'], '2026-11-23')
        self.assertEqual(entry['notes'], '<script>bad()</script>')
        self.assertEqual(entry['edit_url'], reverse('teeth:entry-edit', args=[self.room.pk, self.entry.pk]))
        self.assertEqual(entry['delete_url'], reverse('teeth:entry-delete', args=[self.room.pk, self.entry.pk]))
        self.client.force_login(self.bob)
        self.assertEqual(self.client.get(reverse('teeth:rooms-api')).json()['results'][0]['id'], self.other.pk)

    def test_foreign_and_missing_room_are_indistinguishable(self):
        self.client.force_login(self.alice)
        responses = [self.client.get(reverse('teeth:entries-api', args=[pk])) for pk in [self.other.pk, 999999]]
        self.assertEqual([r.status_code for r in responses], [404, 404])
        self.assertEqual(responses[0].json(), responses[1].json())
        self.assertEqual(responses[0].json()['error']['code'], 'not_found')


    def test_only_get_method_is_exposed(self):
        self.client.force_login(self.alice)
        for url in self.endpoints():
            for method in ['head', 'options', 'put', 'patch', 'delete']:
                with self.subTest(url=url, method=method):
                    response = getattr(self.client, method)(url)
                    self.assertEqual(response.status_code, 405)
                    self.assertEqual(response['Allow'], 'GET')


class PaginationAPITests(CacheTestCase):
    def setUp(self):
        super().setUp()
        from .models import Game
        from django.utils import timezone
        self.user = get_user_model().objects.create_user(username='pages')
        self.client.force_login(self.user)
        self.rooms = [Room.objects.create(owner=self.user, name=f'Journal {i}', code=f'page-{i}') for i in range(23)]
        self.entries = [Game.objects.create(room=self.rooms[0], date=date(2026, 11, 23), adjustment=f'Entry {i}') for i in range(23)]
        stamp = timezone.now()
        Room.objects.filter(owner=self.user).update(created_at=stamp)
        Game.objects.filter(room=self.rooms[0]).update(created_at=stamp)
        self.urls = [reverse('teeth:rooms-api'), reverse('teeth:entries-api', args=[self.rooms[0].pk])]

    def test_slices_and_stable_order(self):
        for url, objects in zip(self.urls, [self.rooms, self.entries]):
            pages = [self.client.get(url, {'page': p, 'page_size': 100}).json() for p in [1, 2, 3]]
            self.assertEqual([len(p['results']) for p in pages], [10, 10, 3])
            self.assertEqual([r['id'] for p in pages for r in p['results']], [o.pk for o in reversed(objects)])
            for page in pages:
                self.assertEqual(page['total_count'], 23)
                self.assertEqual(page['total_pages'], 3)
                self.assertEqual(page['page_size'], 10)
            self.assertFalse(pages[0]['has_previous'])
            self.assertTrue(pages[0]['has_next'])
            self.assertFalse(pages[2]['has_next'])
            self.assertTrue(pages[2]['has_previous'])
            cache.clear()  # Verify the database slice on a cold request.
            with CaptureQueriesContext(connection) as queries:
                self.client.get(url, {'page': 2})
            self.assertTrue(any('LIMIT 10 OFFSET 10' in q['sql'] for q in queries))

    def test_normalization(self):
        for url in self.urls:
            for query in ['', '?page=abc', '?page=0', '?page=-1', '?page=1.5', '?page=1&page=2', '?page=', '?page=999999999999999999999999999999999999999999']:
                expected = 3 if '999999' in query else 1
                with self.subTest(url=url, query=query):
                    self.assertEqual(self.client.get(url + query).json()['page'], expected)
            self.assertEqual(self.client.get(url, {'page': 99}).json()['page'], 3)

    def test_empty_lists(self):
        from .models import Game
        Game.objects.all().delete()
        response = self.client.get(self.urls[1], {'page': 2}).json()
        self.assertEqual(response, {'results': [], 'page': 1, 'page_size': 10, 'total_count': 0, 'total_pages': 1, 'has_previous': False, 'has_next': False})
        Room.objects.all().delete()
        self.assertEqual(self.client.get(self.urls[0]).json(), response)


class AJAXPageTests(CacheTestCase):
    def test_detail_renders_container_not_all_entries(self):
        from .models import Game
        user = get_user_model().objects.create_user(username='detail-ajax')
        room = Room.objects.create(owner=user, name='Detail', code='detail')
        Game.objects.create(room=room, date=date(2026, 11, 23), adjustment='private-entry-marker')
        self.client.force_login(user)
        response = self.client.get(reverse('teeth:room-detail', args=[room.pk]))
        self.assertContains(response, 'data-kind="entries"')
        self.assertContains(response, reverse('teeth:entries-api', args=[room.pk]))
        self.assertNotContains(response, 'private-entry-marker')
        self.assertContains(response, 'pagination.js')


class PageQueryTests(CacheTestCase):
    def test_authenticated_shell_does_not_query_full_collection(self):
        user = get_user_model().objects.create_user(username="shell")
        Room.objects.create(owner=user, name="shell data", code="shell")
        self.client.force_login(user)
        with CaptureQueriesContext(connection) as queries:
            self.client.get(reverse("teeth:room-list"))
        self.assertFalse(any(Room._meta.db_table in q["sql"] for q in queries))


@override_settings(CACHES=ROOM_TEST_CACHES)
class RoomCacheHelperTests(SimpleTestCase):
    def setUp(self):
        cache.clear()

    def test_owner_page_date_and_empty_payload_isolation(self):
        from . import room_cache as rc
        version = rc.get_room_list_version(1)
        self.assertEqual(version, rc.get_room_list_version(1))
        self.assertNotEqual(version, rc.get_room_list_version(2))
        today = date(2026, 11, 23)
        rc.set_room_list_page(1, version, today, 1, {'results': []})
        self.assertEqual(rc.get_room_list_page(1, version, today, 1), {'results': []})
        for owner, day, page in [(2, today, 1), (1, today, 2), (1, date(2026, 11, 24), 1)]:
            self.assertIsNone(rc.get_room_list_page(owner, version, day, page))

    def test_generation_eviction_cannot_resurrect_old_pages(self):
        from . import room_cache as rc
        with patch.object(cache, 'add', wraps=cache.add) as add:
            old = rc.get_room_list_version(1)
        key = add.call_args.args[0]
        today = date(2026, 11, 23)
        rc.set_room_list_page(1, old, today, 1, {'results': ['old']})
        cache.delete(key)
        new = rc.get_room_list_version(1)
        self.assertNotEqual(new, old)
        self.assertIsNone(rc.get_room_list_page(1, new, today, 1))
        self.assertEqual(rc.get_room_list_page(1, old, today, 1)['results'], ['old'])

    def test_initialization_reads_the_winning_concurrent_token(self):
        from . import room_cache as rc
        real_add = cache.add
        def concurrent_add(key, value, **kwargs):
            real_add(key, 'other-winner', **kwargs)
            return real_add(key, value, **kwargs)
        with patch.object(cache, 'add', side_effect=concurrent_add):
            self.assertEqual(rc.get_room_list_version(1), 'other-winner')

    def test_ttl_and_owner_invalidation(self):
        from . import room_cache as rc
        alice = rc.get_room_list_version(1)
        bob = rc.get_room_list_version(2)
        with patch.object(cache, 'set', wraps=cache.set) as write:
            rc.set_room_list_page(1, alice, date(2026, 11, 23), 1, {'results': []})
            self.assertEqual(write.call_args.kwargs['timeout'], 60)
        with patch.object(cache, 'set', wraps=cache.set) as write:
            rc.invalidate_room_list(1)
            self.assertIsNone(write.call_args.kwargs['timeout'])
        self.assertNotEqual(rc.get_room_list_version(1), alice)
        self.assertEqual(rc.get_room_list_version(2), bob)

    def test_unavailable_initialization_skips_cache(self):
        from . import room_cache as rc
        with patch.object(cache, 'get', return_value=None), patch.object(cache, 'add', return_value=False):
            self.assertIsNone(rc.get_room_list_version(1))


@override_settings(CACHES=ROOM_TEST_CACHES)
class RoomCacheInvalidationTests(TestCase):
    def setUp(self):
        cache.clear()
        self.alice = get_user_model().objects.create_user(username='cache-owner-a')
        self.bob = get_user_model().objects.create_user(username='cache-owner-b')
        self.room = Room.objects.create(owner=self.alice, name='cached', code='cached')

    def version(self, user=None):
        from .room_cache import get_room_list_version
        return get_room_list_version((user or self.alice).pk)

    def test_create_changes_generation_only_after_commit(self):
        before = self.version()
        bob = self.version(self.bob)
        with self.captureOnCommitCallbacks(execute=True) as callbacks:
            Room.objects.create(owner=self.alice, name='new', code='new')
            self.assertEqual(self.version(), before)
        self.assertEqual(len(callbacks), 1)
        self.assertNotEqual(self.version(), before)
        self.assertEqual(self.version(self.bob), bob)

    def test_reminder_updates_clear_and_delete_rotate_generation(self):
        for value in [date(2027, 1, 1), None]:
            before = self.version()
            with self.captureOnCommitCallbacks(execute=True):
                self.room.next_visit_date = value
                self.room.save(update_fields=['next_visit_date'])
            self.assertNotEqual(self.version(), before)
        before = self.version()
        with self.captureOnCommitCallbacks(execute=True):
            self.room.delete()
        self.assertNotEqual(self.version(), before)

    def test_transfer_invalidates_old_and_new_owner(self):
        alice, bob = self.version(), self.version(self.bob)
        with self.captureOnCommitCallbacks(execute=True) as callbacks:
            self.room.owner = self.bob
            self.room.save()
        self.assertEqual(len(callbacks), 2)
        self.assertNotEqual(self.version(), alice)
        self.assertNotEqual(self.version(self.bob), bob)

    def test_rollback_discards_invalidation(self):
        from django.db import transaction
        before = self.version()
        with self.captureOnCommitCallbacks(execute=True) as callbacks:
            try:
                with transaction.atomic():
                    self.room.notes = 'rolled back'
                    self.room.save()
                    raise ValueError('rollback test')
            except ValueError:
                pass
        self.assertEqual(callbacks, [])
        self.assertEqual(self.version(), before)
        self.room.refresh_from_db()
        self.assertEqual(self.room.notes, '')

    def test_admin_save_and_bulk_delete_follow_same_invalidation(self):
        from django.contrib import admin
        room_admin = admin.site._registry[Room]
        before = self.version()
        with self.captureOnCommitCallbacks(execute=True):
            self.room.notes = 'admin edit'
            room_admin.save_model(None, self.room, None, change=True)
        self.assertNotEqual(self.version(), before)
        before = self.version()
        with self.captureOnCommitCallbacks(execute=True):
            room_admin.delete_queryset(None, Room.objects.filter(pk=self.room.pk))
        self.assertNotEqual(self.version(), before)

    def test_raw_fixture_skips_hooks_and_ready_is_idempotent(self):
        from django.apps import apps
        from django.db.models.signals import pre_save, post_save
        config = apps.get_app_config('teeth')
        config.ready()
        config.ready()
        before = self.version()
        with self.captureOnCommitCallbacks(execute=True) as callbacks:
            pre_save.send(sender=Room, instance=self.room, raw=True, using='default', update_fields=None)
            post_save.send(sender=Room, instance=self.room, raw=True, using='default', update_fields=None, created=False)
        self.assertEqual(callbacks, [])
        self.assertEqual(self.version(), before)
        with self.captureOnCommitCallbacks(execute=True) as callbacks:
            self.room.save()
        self.assertEqual(len(callbacks), 1)


class RoomCacheFixture(CacheTestCase):
    def setUp(self):
        super().setUp()
        self.alice = get_user_model().objects.create_user(username='warm-alice')
        self.bob = get_user_model().objects.create_user(username='warm-bob')
        self.rooms = [Room.objects.create(owner=self.alice, name=f'Journal {i}', code=f'warm-{i}') for i in range(20)]
        self.other = Room.objects.create(owner=self.bob, name='Bob private', code='warm-bob')
        self.client.force_login(self.alice)
        self.url = reverse('teeth:rooms-api')

    def read(self, page=1):
        return self.client.get(self.url, {'page': page})

    def assert_no_room_queries(self, queries):
        self.assertFalse(any(Room._meta.db_table in q['sql'] for q in queries))

class RoomCacheAPITests(RoomCacheFixture):
    def test_warm_page_reuses_complete_payload_without_room_sql(self):
        with CaptureQueriesContext(connection) as cold:
            first = self.read(2)
        self.assertTrue(any(Room._meta.db_table in q['sql'] for q in cold))
        with CaptureQueriesContext(connection) as warm:
            second = self.read(2)
        self.assertEqual(first.json(), second.json())
        self.assert_no_room_queries(warm)
        self.assertIn('no-store', second['Cache-Control'])
        self.assertIn('private', second['Cache-Control'])
        self.client.force_login(self.bob)
        data = self.read().json()
        self.assertEqual(data['total_count'], 1)
        self.assertEqual(data['results'][0]['name'], 'Bob private')

    def test_empty_list_is_a_warm_hit(self):
        self.client.force_login(get_user_model().objects.create_user(username='empty-owner'))
        first = self.read().json()
        self.assertEqual(first['results'], [])
        with CaptureQueriesContext(connection) as queries:
            second = self.read().json()
        self.assertEqual(first, second)
        self.assert_no_room_queries(queries)

    def test_invalid_pages_store_only_actual_page_keys(self):
        for query, expected in [('', 1), ('?page=abc', 1), ('?page=0', 1), ('?page=-1', 1), ('?page=1.5', 1), ('?page=1&page=2', 1), ('?page=0002', 2), ('?page=99', 2), ('?page=' + '9' * 5000, 2)]:
            with self.subTest(query=query[:40]):
                cache.clear()
                with patch.object(cache, 'set', wraps=cache.set) as write:
                    data = self.client.get(self.url + query).json()
                self.assertEqual(data['page'], expected)
                page_keys = [call.args[0] for call in write.call_args_list if ':page:' in call.args[0]]
                self.assertEqual(len(page_keys), 1)
                self.assertTrue(page_keys[0].endswith(f':page:{expected}'))
                self.assertLess(len(page_keys[0]), 200)
                with CaptureQueriesContext(connection) as warm:
                    self.read(expected)
                self.assert_no_room_queries(warm)

    def test_auth_method_and_entries_do_not_access_journal_cache(self):
        self.client.logout()
        with patch.object(cache, 'get') as read, patch.object(cache, 'set') as write:
            self.assertEqual(self.client.get(self.url).status_code, 401)
            read.assert_not_called()
            write.assert_not_called()
        self.client.force_login(self.alice)
        with patch.object(cache, 'get') as read, patch.object(cache, 'set') as write:
            self.assertEqual(self.client.post(self.url).status_code, 405)
            self.assertEqual(self.client.get(reverse('teeth:entries-api', args=[self.rooms[0].pk])).status_code, 200)
            read.assert_not_called()
            write.assert_not_called()


class RoomCacheFreshnessTests(RoomCacheFixture):
    def test_ttl_expires_without_renewal_on_hit(self):
        with patch('time.time', return_value=1000):
            self.read(2)
        with patch('time.time', return_value=1059):
            with CaptureQueriesContext(connection) as queries:
                self.read(2)
            self.assert_no_room_queries(queries)
        with patch('time.time', return_value=1060):
            with CaptureQueriesContext(connection) as queries:
                self.read(2)
            self.assertTrue(any(Room._meta.db_table in q['sql'] for q in queries))

    def test_taipei_midnight_rebuilds_derived_fields(self):
        from django.utils import timezone
        from datetime import datetime
        from datetime import timezone as dt_timezone
        room = self.rooms[-1]
        with self.captureOnCommitCallbacks(execute=True):
            room.start_date = date(2026, 11, 22)
            room.end_date = date(2026, 11, 24)
            room.next_visit_date = date(2026, 11, 24)
            room.save()
        with patch.object(timezone, 'now', return_value=datetime(2026, 11, 23, 15, 59, 59, tzinfo=dt_timezone.utc)):
            before = self.read().json()['results'][0]
        with patch.object(timezone, 'now', return_value=datetime(2026, 11, 23, 16, 0, 0, tzinfo=dt_timezone.utc)):
            after = self.read().json()['results'][0]
        self.assertEqual((before['days_worn'], before['progress'], before['days_until_visit']), (1, 50, 1))
        self.assertEqual((after['days_worn'], after['progress'], after['days_until_visit']), (2, 100, 0))

    def test_payload_constructed_across_midnight_is_not_cached(self):
        from . import room_cache as rc
        from django.utils import timezone
        dates = iter([date(2026, 11, 23)])
        def rollover(*args, **kwargs):
            return next(dates, date(2026, 11, 24))
        with patch.object(timezone, 'localdate', side_effect=rollover), patch.object(rc, 'set_room_list_page', wraps=rc.set_room_list_page) as write:
            self.assertEqual(self.read().status_code, 200)
        write.assert_not_called()

    def test_late_reader_populates_only_captured_generation(self):
        from . import room_cache as rc
        from .views import RoomsAPIView
        from django.utils import timezone
        old_version = rc.get_room_list_version(self.alice.pk)
        original = RoomsAPIView.page_data
        def write_between_query_and_cache(view, request, queryset, serialize):
            payload = original(view, request, queryset, serialize)
            with self.captureOnCommitCallbacks(execute=True):
                Room.objects.create(owner=self.alice, name='concurrent new', code='concurrent-new')
            return payload
        with patch.object(RoomsAPIView, 'page_data', new=write_between_query_and_cache):
            old = self.read().json()
        self.assertEqual(old['total_count'], 20)
        new_version = rc.get_room_list_version(self.alice.pk)
        self.assertNotEqual(old_version, new_version)
        old_cached = rc.get_room_list_page(self.alice.pk, old_version, timezone.localdate(), 1)
        self.assertIsNotNone(old_cached)
        self.assertEqual(old_cached['total_count'], 20)
        self.assertIsNone(rc.get_room_list_page(self.alice.pk, new_version, timezone.localdate(), 1))
        fresh = self.read().json()
        self.assertEqual(fresh['total_count'], 21)
        self.assertEqual(fresh['results'][0]['name'], 'concurrent new')


class RoomCacheFailureTests(RoomCacheFixture):
    def test_cache_read_failures_bypass_remaining_cache_operations(self):
        from . import room_cache as rc
        from redis.exceptions import ConnectionError as RedisConnectionError, TimeoutError as RedisTimeoutError
        for error_type in [RedisConnectionError, RedisTimeoutError, OSError]:
            for stage in ['version', 'add', 'page']:
                with self.subTest(error=error_type.__name__, stage=stage):
                    cache.clear()
                    version = rc.get_room_list_version(self.alice.pk)
                    error = error_type('redis://private-user:private-password@private-host')
                    if stage == 'version':
                        failure = patch.object(cache, 'get', side_effect=error)
                    elif stage == 'add':
                        cache.clear()
                        failure = patch.object(cache, 'add', side_effect=error)
                    else:
                        failure = patch.object(cache, 'get', side_effect=[version, error])
                    with failure, patch.object(cache, 'set', wraps=cache.set) as write, self.assertLogs('apps.teeth.room_cache', level='WARNING') as logs:
                        response = self.read()
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(response.json()['total_count'], 20)
                    write.assert_not_called()
                    self.assertNotIn('private-', ' '.join(logs.output))
                    self.assertNotIn('Journal 19', ' '.join(logs.output))

    def test_page_population_failure_does_not_change_successful_response(self):
        from . import room_cache as rc
        from redis.exceptions import TimeoutError as RedisTimeoutError
        rc.get_room_list_version(self.alice.pk)
        with patch.object(cache, 'set', side_effect=RedisTimeoutError('secret')), self.assertLogs('apps.teeth.room_cache', level='WARNING') as logs:
            response = self.read()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['total_count'], 20)
        self.assertNotIn('secret', ' '.join(logs.output))

    def test_failed_invalidation_preserves_write_and_original_ttl(self):
        from redis.exceptions import ConnectionError as RedisConnectionError
        with patch('time.time', return_value=1000):
            self.read()
        with patch('time.time', return_value=1030), patch.object(cache, 'set', side_effect=RedisConnectionError('secret')), self.assertLogs('apps.teeth.room_cache', level='WARNING') as logs:
            with self.captureOnCommitCallbacks(execute=True):
                response = self.client.post(reverse('teeth:room-create'), {
                    'name': 'outage new', 'code': 'outage-new',
                    'start_date': '2026-01-01', 'end_date': '2027-01-01',
                })
        self.assertEqual(response.status_code, 302)
        self.assertTrue(Room.objects.filter(name='outage new').exists())
        self.assertNotIn('secret', ' '.join(logs.output))
        with patch('time.time', return_value=1059):
            self.assertEqual(self.read().json()['total_count'], 20)
        with patch('time.time', return_value=1060):
            self.assertEqual(self.read().json()['total_count'], 21)

    def test_programming_and_database_errors_are_not_cache_misses(self):
        from .views import RoomsAPIView
        from django.db import DatabaseError
        with patch.object(cache, 'get', side_effect=ValueError('programming error')):
            with self.assertRaises(ValueError):
                self.read()
        with patch.object(RoomsAPIView, 'page_data', side_effect=DatabaseError('database error')):
            with self.assertRaises(DatabaseError):
                self.read()


class RoomCacheWorkflowTests(RoomCacheFixture):
    def test_created_journal_rebuilds_all_pages_without_evicting_bob(self):
        self.read(1)
        self.read(2)
        self.client.force_login(self.bob)
        bob_before = self.read().json()
        self.client.force_login(self.alice)
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(reverse('teeth:room-create'), {
                'name': 'new journal 21', 'code': 'new-journal-21',
                'start_date': '2026-01-01', 'end_date': '2027-01-01',
            })
        self.assertEqual(response.status_code, 302)
        first, second, third = [self.read(p).json() for p in [1, 2, 3]]
        self.assertEqual(first['results'][0]['name'], 'new journal 21')
        self.assertEqual([p['total_count'] for p in [first, second, third]], [21, 21, 21])
        self.assertEqual([len(p['results']) for p in [first, second, third]], [10, 10, 1])
        self.client.force_login(self.bob)
        with CaptureQueriesContext(connection) as queries:
            bob_after = self.read().json()
        self.assertEqual(bob_before, bob_after)
        self.assert_no_room_queries(queries)

    def test_reminder_views_and_owner_transfer_refresh_warmed_pages(self):
        room = self.rooms[-1]
        self.read()
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(reverse('teeth:next-visit-edit', args=[room.pk]), {'next_visit_date': '2027-01-10'})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.read().json()['results'][0]['next_visit_date'], '2027-01-10')
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(reverse('teeth:next-visit-clear', args=[room.pk]))
        self.assertEqual(response.status_code, 302)
        self.assertIsNone(self.read().json()['results'][0]['next_visit_date'])
        self.client.force_login(self.bob)
        self.read()
        with self.captureOnCommitCallbacks(execute=True):
            room.owner = self.bob
            room.save()
        self.assertEqual(self.read().json()['total_count'], 2)
        self.client.force_login(self.alice)
        data = self.read().json()
        self.assertEqual(data['total_count'], 19)
        self.assertNotIn(room.pk, [r['id'] for r in data['results']])
        with self.captureOnCommitCallbacks(execute=True):
            self.rooms[-2].delete()
        self.assertEqual(self.read().json()['total_count'], 18)
