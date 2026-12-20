import logging
from celery import shared_task

logger = logging.getLogger(__name__)


@shared_task
def log_beat_heartbeat():
    logger.info("Celery Beat heartbeat task completed.")

@shared_task
def send_visit_reminders():
    """Daily scan; opt-in, verified email, one reminder per appointment date."""
    import os
    from datetime import timedelta
    import requests
    from django.db import transaction
    from django.utils import timezone
    from allauth.account.models import EmailAddress
    from apps.teeth.models import Room

    token = os.getenv("RESEND_API_KEY")
    sender = os.getenv("REMINDER_FROM_EMAIL", "Smile Journey <noreply@nabii.stream>")
    if not token:
        logger.warning("Visit reminders skipped: email provider not configured.")
        return {"sent": 0, "configured": False}
    tomorrow = timezone.localdate() + timedelta(days=1)
    ids = list(Room.objects.filter(email_reminder=True, next_visit_date=tomorrow).exclude(reminder_sent_for=tomorrow).values_list("pk", flat=True))
    sent = failed = skipped = 0
    for room_id in ids:
        with transaction.atomic():
            room = Room.objects.select_for_update().filter(pk=room_id, email_reminder=True, next_visit_date=tomorrow).exclude(reminder_sent_for=tomorrow).first()
            if not room:
                continue
            email = EmailAddress.objects.filter(user_id=room.owner_id, verified=True).order_by("-primary", "pk").first()
            if not email:
                skipped += 1
                continue
            try:
                response = requests.post(
                    "https://api.resend.com/emails",
                    headers={"Authorization": f"Bearer {token}", "Idempotency-Key": f"smile-visit-{room.pk}-{tomorrow.isoformat()}"},
                    json={"from": sender, "to": [email.email], "subject": "Smile Journey｜明天的預約提醒", "text": "提醒你明天有自己設定的回診預約，記得確認預約時間。"},
                    timeout=10,
                )
                response.raise_for_status()
            except requests.RequestException:
                logger.warning("Visit reminder provider request failed.")
                failed += 1
                continue
            room.reminder_sent_for = tomorrow
            room.save(update_fields=["reminder_sent_for"])
            sent += 1
    return {"sent": sent, "failed": failed, "skipped": skipped}
