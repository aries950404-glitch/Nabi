from django.apps import AppConfig


class teethConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.teeth"
    verbose_name = "牙套日誌"


    def ready(self):
        from . import signals  # noqa: F401
