
from django.db import models
from django.conf import settings
from django.utils import timezone


# LINE 群組（保留原本資料庫結構）
class LineGroup(models.Model):
    group_id = models.CharField(
        max_length=50,
        unique=True,
        verbose_name="LINE 群組 ID",
    )
    display_name = models.CharField(
        max_length=100,
        verbose_name="群組顯示名稱",
    )
    created_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name="建立時間",
    )

    class Meta:
        verbose_name = "LINE 群組"
        verbose_name_plural = "LINE 群組"

    def __str__(self):
        return self.display_name


# 規則（保留原本資料庫結構）
class Rule(models.Model):
    name = models.CharField(
        max_length=100,
        verbose_name="規則名稱",
    )
    created_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name="建立時間",
    )

    class Meta:
        verbose_name = "規則"
        verbose_name_plural = "規則"

    def __str__(self):
        return self.name


# 牙套日誌
class Room(models.Model):
    name = models.CharField(
        max_length=100,
        verbose_name="牙套種類",
    )

    code = models.CharField(
        max_length=50,
        unique=True,
        verbose_name="預計矯正時間",
    )

    start_date = models.DateField(
        null=True,
        blank=True,
        verbose_name="開始日期",
    )

    end_date = models.DateField(
        null=True,
        blank=True,
        verbose_name="預計結束日期",
    )
    next_visit_date = models.DateField(
    null=True,
    blank=True,
    verbose_name="下次回診日期",
    )

    email_reminder = models.BooleanField(default=False, verbose_name="Email 回診提醒")
    reminder_sent_for = models.DateField(null=True, blank=True)

    notes = models.TextField(
        blank=True,
        verbose_name="備註",
    )

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="rooms",
        verbose_name="擁有者",
    )

    line_group = models.OneToOneField(
        LineGroup,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="room",
        verbose_name="LINE 群組",
    )

    rules = models.ManyToManyField(
        Rule,
        blank=True,
        related_name="rooms",
        verbose_name="規則",
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name="建立時間",
    )

    class Meta:
        verbose_name = "牙套日誌"
        verbose_name_plural = "牙套日誌"
        ordering = ("-created_at",)

    def __str__(self):
        return self.name

    # 已配戴天數
    @property
    def days_worn(self):
        if not self.start_date:
            return 0

        today = timezone.localdate()

        return max(
            0,
            (today - self.start_date).days
        )

    # 預估療程進度百分比
    @property
    def progress(self):
        if not self.start_date or not self.end_date:
            return 0

        total_days = (
            self.end_date - self.start_date
        ).days

        if total_days <= 0:
            return 0

        elapsed_days = (
            timezone.localdate() - self.start_date
        ).days

        percentage = (
            elapsed_days / total_days
        ) * 100

        return round(
            max(0, min(100, percentage))
        )
    
    @property
    def days_until_visit(self):
        if not self.next_visit_date:
            return None

        return (
            self.next_visit_date - timezone.localdate()
        ).days



# 回診紀錄
class Game(models.Model):
    room = models.ForeignKey(
        Room,
        on_delete=models.CASCADE,
        related_name="entries",
        verbose_name="所屬牙套日誌",
    )

    date = models.DateField(
        verbose_name="回診日期",
    )

    adjustment = models.CharField(
        max_length=200,
        verbose_name="牙套調整內容",
    )

    condition = models.TextField(
        blank=True,
        verbose_name="牙齒狀況",
    )

    photo_key = models.CharField(max_length=255, blank=True, editable=False)

    notes = models.TextField(
        blank=True,
        verbose_name="備註",
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name="建立時間",
    )

    class Meta:
        verbose_name = "牙套紀錄"
        verbose_name_plural = "牙套紀錄"
        ordering = ("-date", "-created_at")

    def __str__(self):
        return f"{self.room.name}｜{self.date}"
