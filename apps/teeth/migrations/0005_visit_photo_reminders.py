from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies = [("teeth", "0004_room_next_visit_date")]
    operations = [
        migrations.AddField(model_name="game", name="photo_key", field=models.CharField(blank=True, editable=False, max_length=255)),
        migrations.AddField(model_name="room", name="email_reminder", field=models.BooleanField(default=False, verbose_name="Email 回診提醒")),
        migrations.AddField(model_name="room", name="reminder_sent_for", field=models.DateField(blank=True, null=True)),
    ]
