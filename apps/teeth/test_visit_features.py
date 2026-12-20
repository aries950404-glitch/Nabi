import os
import tempfile
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from allauth.account.models import EmailAddress
from apps.core.tasks import send_visit_reminders
from .models import Game, Room

@override_settings(CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}})
class VisitFeaturesTests(TestCase):
    def setUp(self):
        self.owner = get_user_model().objects.create_user(username="test-owner")
        self.other = get_user_model().objects.create_user(username="test-other")
        self.room = Room.objects.create(name="Test", code="12", owner=self.owner)
        self.client.force_login(self.owner)
        self.storage_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.storage_dir.cleanup)
        self.storage_override = override_settings(STORAGES={
            "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
            "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
            "user_uploads": {"BACKEND": "django.core.files.storage.FileSystemStorage",
                             "OPTIONS": {"location": self.storage_dir.name}},
        })
        self.storage_override.enable()
        self.addCleanup(self.storage_override.disable)

    def test_upload_and_owner_only(self):
        from base64 import b64decode
        photo = b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jT1sAAAAASUVORK5CYII=")
        self.assertEqual(self.client.post(reverse("teeth:entry-create", args=[self.room.pk]),
            {"date": "2026-12-20", "adjustment": "Demo",
             "photo": SimpleUploadedFile("demo.png", photo, content_type="image/png")}).status_code, 302)
        entry = Game.objects.get(room=self.room)
        url = reverse("teeth:entry-photo", args=[self.room.pk, entry.pk])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(b"".join(response.streaming_content), photo)
        response.close()
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_invalid_upload(self):
        response = self.client.post(reverse("teeth:entry-create", args=[self.room.pk]),
            {"date": "2026-12-20", "adjustment": "Demo",
             "photo": SimpleUploadedFile("x.png", b"not image")})
        self.assertEqual(response.status_code, 400)
        self.assertFalse(Game.objects.exists())

    def test_reminder_opt_in_verified_deduplicated(self):
        EmailAddress.objects.create(user=self.owner, email="owner@example.test", verified=True, primary=True)
        self.room.next_visit_date = timezone.localdate() + timedelta(days=1)
        self.room.save()
        with patch.dict(os.environ, {"RESEND_API_KEY": "mock-only"}), patch("requests.post") as post:
            self.assertEqual(send_visit_reminders()["sent"], 0)
            self.room.email_reminder = True
            self.room.save()
            self.assertEqual(send_visit_reminders()["sent"], 1)
            self.assertEqual(send_visit_reminders()["sent"], 0)
            self.assertEqual(post.call_count, 1)
