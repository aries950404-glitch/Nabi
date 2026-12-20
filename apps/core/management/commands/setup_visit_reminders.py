from django.core.management.base import BaseCommand
from django_celery_beat.models import CrontabSchedule, PeriodicTask

class Command(BaseCommand):
    help = "Register opt-in visit reminder scan daily at 09:00 Asia/Taipei."

    def handle(self, *args, **options):
        schedule = CrontabSchedule.objects.filter(minute="0", hour="9", day_of_week="*", day_of_month="*", month_of_year="*", timezone="Asia/Taipei").first()
        if schedule is None:
            schedule = CrontabSchedule.objects.create(minute="0", hour="9", day_of_week="*", day_of_month="*", month_of_year="*", timezone="Asia/Taipei")
        PeriodicTask.objects.update_or_create(name="Smile Journey daily visit reminders", defaults={"task": "apps.core.tasks.send_visit_reminders", "crontab": schedule, "interval": None, "solar": None, "clocked": None, "enabled": True})
        self.stdout.write(self.style.SUCCESS("Daily visit reminders registered (09:00 Asia/Taipei)."))
