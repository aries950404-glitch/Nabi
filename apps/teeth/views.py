
from datetime import date

from django.shortcuts import get_object_or_404, redirect, render
from django.views import View
from django.http import JsonResponse, FileResponse, Http404
from django.core.paginator import Paginator
import re
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.utils.decorators import method_decorator
from django.utils import timezone
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db import IntegrityError, transaction

from .models import Room, Game
from . import room_cache, photos
from django.core.exceptions import ValidationError
from django.core.files.storage import storages
import logging

logger = logging.getLogger(__name__)


# 新增牙套日誌
class RoomCreateView(LoginRequiredMixin, View):
    template_name = "teeth/room_create.html"

    def get(self, request):
        return render(request, self.template_name)

    def post(self, request):
        name = request.POST.get("name", "").strip()
        code = request.POST.get("code", "").strip()
        start_date = request.POST.get("start_date", "").strip()
        end_date = request.POST.get("end_date", "").strip()
        notes = request.POST.get("notes", "").strip()

        context = {
            "name": name,
            "code": code,
            "start_date": start_date,
            "end_date": end_date,
            "notes": notes,
        }

        # 檢查必填欄位
        if not name or not code or not start_date or not end_date:
            context["error"] = "請填寫所有必填欄位喔！💜"
            return render(
                request,
                self.template_name,
                context,
                status=400,
            )

        # 檢查日期格式
        try:
            start = date.fromisoformat(start_date)
            end = date.fromisoformat(end_date)
        except ValueError:
            context["error"] = "日期格式不正確，請重新選擇。"
            return render(
                request,
                self.template_name,
                context,
                status=400,
            )

        # 結束日期不能早於開始日期
        if end <= start:
            context["error"] = "預計結束日期必須晚於開始日期喔！💜"
            return render(
                request,
                self.template_name,
                context,
                status=400,
            )

        # 檢查預計矯正時間是否重複
        if Room.objects.filter(code=code).exists():
            context["error"] = (
                "這個預計矯正時間已經被使用，"
                "請重新填寫。"
            )
            return render(
                request,
                self.template_name,
                context,
                status=400,
            )

        # 儲存資料
        try:
            with transaction.atomic():
                room = Room.objects.create(
                    name=name,
                    code=code,
                    owner=request.user,
                    start_date=start,
                    end_date=end,
                    notes=notes,
                )
        except IntegrityError:
            context["error"] = "資料無法儲存，請檢查是否有重複內容。"
            return render(
                request,
                self.template_name,
                context,
                status=400,
            )

        return redirect(
            "teeth:room-detail",
            room_id=room.id
        )


# 牙套日誌列表
class RoomListView(View):
    template_name = "teeth/room_list.html"

    def get(self, request):
        return render(
            request,
            self.template_name,
            {"rooms": []},
        )


# 牙套日誌詳細資料
class RoomDetailView(LoginRequiredMixin, View):
    template_name = "teeth/room_detail.html"

    def get(self, request, room_id):
        room = get_object_or_404(
            Room,
            id=room_id,
            owner=request.user
        )

        return render(
            request,
            self.template_name,
            {"room": room},
        )

# 新增回診紀錄
class EntryCreateView(LoginRequiredMixin, View):
    template_name = "teeth/entry_create.html"

    def get(self, request, room_id):
        room = get_object_or_404(
            Room,
            id=room_id,
            owner=request.user,
        )

        return render(
            request,
            self.template_name,
            {"room": room},
        )

    def post(self, request, room_id):
        room = get_object_or_404(
            Room,
            id=room_id,
            owner=request.user,
        )

        date_value = request.POST.get("date", "").strip()
        adjustment = request.POST.get(
            "adjustment", ""
        ).strip()
        condition = request.POST.get(
            "condition", ""
        ).strip()
        notes = request.POST.get("notes", "").strip()

        context = {
            "room": room,
            "date_value": date_value,
            "adjustment": adjustment,
            "condition": condition,
            "notes": notes,
        }

        if not date_value or not adjustment:
            context["error"] = "請填寫回診日期與調整內容 💜"
            return render(
                request,
                self.template_name,
                context,
                status=400,
            )

        try:
            from datetime import date
            visit_date = date.fromisoformat(date_value)
        except ValueError:
            context["error"] = "回診日期格式不正確。"
            return render(
                request,
                self.template_name,
                context,
                status=400,
            )

        if len(adjustment) > 200:
            context["error"] = "調整內容不能超過 200 個字。"
            return render(
                request,
                self.template_name,
                context,
                status=400,
            )

        photo_key = ""
        upload = request.FILES.get("photo")
        if upload:
            try:
                photo_key = photos.save_photo(upload)
            except ValidationError as exc:
                context["error"] = exc.messages[0]
                return render(request, self.template_name, context, status=400)
            except Exception:
                logger.warning("Visit photo upload failed.")
                context["error"] = "照片上傳失敗，請稍後重試或不附照片儲存。"
                return render(request, self.template_name, context, status=503)
        try:
            Game.objects.create(
                room=room, date=visit_date, adjustment=adjustment,
                condition=condition, notes=notes, photo_key=photo_key,
            )
        except Exception:
            photos.remove_photo(photo_key)
            raise

        return redirect(
            "teeth:room-detail",
            room_id=room.id,
        )

# 編輯回診紀錄
class EntryUpdateView(LoginRequiredMixin, View):
    template_name = "teeth/entry_edit.html"

    def get_entry(self, request, room_id, entry_id):
        return get_object_or_404(
            Game,
            id=entry_id,
            room_id=room_id,
            room__owner=request.user,
        )

    def get(self, request, room_id, entry_id):
        entry = self.get_entry(request, room_id, entry_id)

        return render(
            request,
            self.template_name,
            {
                "room": entry.room,
                "entry": entry,
                "date_value": entry.date.isoformat(),
                "adjustment": entry.adjustment,
                "condition": entry.condition,
                "notes": entry.notes,
            },
        )

    def post(self, request, room_id, entry_id):
        entry = self.get_entry(request, room_id, entry_id)

        date_value = request.POST.get("date", "").strip()
        adjustment = request.POST.get("adjustment", "").strip()
        condition = request.POST.get("condition", "").strip()
        notes = request.POST.get("notes", "").strip()

        context = {
            "room": entry.room,
            "entry": entry,
            "date_value": date_value,
            "adjustment": adjustment,
            "condition": condition,
            "notes": notes,
        }

        if not date_value or not adjustment:
            context["error"] = "請填寫回診日期與調整內容 💜"
            return render(
                request,
                self.template_name,
                context,
                status=400,
            )

        try:
            visit_date = date.fromisoformat(date_value)
        except ValueError:
            context["error"] = "日期格式不正確，請重新選擇。"
            return render(
                request,
                self.template_name,
                context,
                status=400,
            )

        if len(adjustment) > 200:
            context["error"] = "調整內容不能超過 200 個字。"
            return render(
                request,
                self.template_name,
                context,
                status=400,
            )

        old_key = entry.photo_key
        new_key = old_key
        upload = request.FILES.get("photo")
        if upload:
            try:
                new_key = photos.save_photo(upload)
            except ValidationError as exc:
                context["error"] = exc.messages[0]
                return render(request, self.template_name, context, status=400)
            except Exception:
                context["error"] = "照片上傳失敗，請稍後重試。"
                return render(request, self.template_name, context, status=503)
        elif request.POST.get("remove_photo") == "1":
            new_key = ""
        entry.photo_key = new_key
        entry.date = visit_date
        entry.adjustment = adjustment
        entry.condition = condition
        entry.notes = notes
        try:
            entry.save()
        except Exception:
            if new_key != old_key:
                photos.remove_photo(new_key)
            raise
        if old_key != new_key:
            transaction.on_commit(lambda: photos.remove_photo(old_key))

        return redirect(
            "teeth:room-detail",
            room_id=entry.room_id,
        )


# 刪除回診紀錄
class EntryDeleteView(LoginRequiredMixin, View):
    template_name = "teeth/entry_delete.html"

    def get_entry(self, request, room_id, entry_id):
        return get_object_or_404(
            Game,
            id=entry_id,
            room_id=room_id,
            room__owner=request.user,
        )

    def get(self, request, room_id, entry_id):
        entry = self.get_entry(request, room_id, entry_id)

        return render(
            request,
            self.template_name,
            {
                "room": entry.room,
                "entry": entry,
            },
        )

    def post(self, request, room_id, entry_id):
        entry = self.get_entry(request, room_id, entry_id)
        room_id = entry.room_id

        entry.delete()

        return redirect(
            "teeth:room-detail",
            room_id=room_id,
        )
    
# 設定下次回診日期
class NextVisitUpdateView(LoginRequiredMixin, View):
    template_name = "teeth/next_visit_edit.html"

    def get_room(self, request, room_id):
        return get_object_or_404(
            Room,
            id=room_id,
            owner=request.user,
        )

    def get(self, request, room_id):
        room = self.get_room(request, room_id)

        return render(
            request,
            self.template_name,
            {"room": room},
        )

    def post(self, request, room_id):
        room = self.get_room(request, room_id)
        date_value = request.POST.get(
            "next_visit_date", ""
        ).strip()

        if date_value:
            try:
                room.next_visit_date = date.fromisoformat(
                    date_value
                )
            except ValueError:
                return render(
                    request,
                    self.template_name,
                    {
                        "room": room,
                        "error": "日期格式不正確，請重新選擇。",
                    },
                    status=400,
                )
        else:
            room.next_visit_date = None

        room.email_reminder = bool(room.next_visit_date and request.POST.get("email_reminder") == "1")
        room.save(update_fields=["next_visit_date", "email_reminder"])

        return redirect(
            "teeth:room-detail",
            room_id=room.id,
        )
    
# 取消下次回診提醒
class NextVisitClearView(LoginRequiredMixin, View):

    def post(self, request, room_id):
        room = get_object_or_404(
            Room,
            id=room_id,
            owner=request.user,
        )

        room.next_visit_date = None
        room.email_reminder = False
        room.save(update_fields=["next_visit_date", "email_reminder"])

        return redirect(
            "teeth:room-detail",
            room_id=room.id,
        )





@method_decorator(never_cache, name="dispatch")
class PrivateListAPIView(View):
    """Keep API authentication/errors JSON, separate from HTML redirects."""

    http_method_names = ["get"]

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return JsonResponse({
                "error": {"code": "authentication_required", "message": "請先登入後再讀取資料。"},
                "login_url": reverse("account_login"),
            }, status=401)
        return super().dispatch(request, *args, **kwargs)

    def http_method_not_allowed(self, request, *args, **kwargs):
        response = JsonResponse({"error": {
            "code": "method_not_allowed", "message": "此端點僅支援 GET。",
        }}, status=405)
        response["Allow"] = "GET"
        return response

    @staticmethod
    def requested_page(request):
        values = request.GET.getlist("page")
        raw = values[0] if len(values) == 1 else "1"
        return (raw.lstrip("0") if re.fullmatch(r"[0-9]+", raw) else "") or "1"

    def page_response(self, request, queryset, serialize):
        return JsonResponse(self.page_data(request, queryset, serialize))

    def page_data(self, request, queryset, serialize):
        paginator = Paginator(queryset, 10)
        raw = self.requested_page(request)
        # Compare decimal strings before int conversion, including huge inputs.
        if raw == "1":
            number = 1
        elif (len(raw), raw) > (len(str(paginator.num_pages)), str(paginator.num_pages)):
            number = paginator.num_pages
        else:
            number = int(raw)
        page = paginator.page(number)
        return {
            "results": [serialize(item) for item in page.object_list],
            "page": page.number, "page_size": 10,
            "total_count": paginator.count, "total_pages": paginator.num_pages,
            "has_previous": page.has_previous(), "has_next": page.has_next(),
        }


class RoomsAPIView(PrivateListAPIView):
    def get(self, request):
        owner_id = request.user.pk
        local_date = timezone.localdate()
        version = room_cache.get_room_list_version(owner_id)
        requested_page = self.requested_page(request)
        # BigAutoField-backed collections cannot have more than 19-digit pages.
        # Huge inputs still go through the existing database normalization.
        if version is not None and len(requested_page) <= 19:
            try:
                cached = room_cache.get_room_list_page(owner_id, version, local_date, requested_page)
            except room_cache.CacheUnavailable:
                version = None  # No further cache operations for this request.
            else:
                if cached is not None:
                    return JsonResponse(cached)
        data = self.page_data(
            request, Room.objects.filter(owner_id=owner_id).order_by("-created_at", "-id"), self.serialize,
        )
        if version is not None and timezone.localdate() == local_date:
            room_cache.set_room_list_page(owner_id, version, local_date, data["page"], data)
        return JsonResponse(data)

    @staticmethod
    def serialize(room):
        def iso(value):
            return value.isoformat() if value else None
        return {
            "id": room.pk, "name": room.name, "code": room.code,
            "start_date": iso(room.start_date), "end_date": iso(room.end_date),
            "next_visit_date": iso(room.next_visit_date), "notes": room.notes,
            "days_worn": room.days_worn, "progress": room.progress,
            "days_until_visit": room.days_until_visit,
            "detail_url": reverse("teeth:room-detail", args=[room.pk]),
            "next_visit_edit_url": reverse("teeth:next-visit-edit", args=[room.pk]),
        }


class EntriesAPIView(PrivateListAPIView):
    def get(self, request, room_id):
        room = Room.objects.filter(pk=room_id, owner=request.user).first()
        if room is None:
            return JsonResponse({"error": {
                "code": "not_found", "message": "找不到此牙套日誌。",
            }}, status=404)
        return self.page_response(request, room.entries.order_by("-date", "-created_at", "-id"), self.serialize)

    @staticmethod
    def serialize(entry):
        return {
            "id": entry.pk, "date": entry.date.isoformat(),
            "adjustment": entry.adjustment, "condition": entry.condition, "notes": entry.notes,
            "photo_url": reverse("teeth:entry-photo", args=[entry.room_id, entry.pk]) if entry.photo_key else None,
            "edit_url": reverse("teeth:entry-edit", args=[entry.room_id, entry.pk]),
            "delete_url": reverse("teeth:entry-delete", args=[entry.room_id, entry.pk]),
        }

@method_decorator(never_cache, name="dispatch")
class EntryPhotoView(LoginRequiredMixin, View):
    def get(self, request, room_id, entry_id):
        entry = get_object_or_404(Game, pk=entry_id, room_id=room_id, room__owner=request.user)
        if not entry.photo_key:
            raise Http404
        try:
            image = storages["user_uploads"].open(entry.photo_key, "rb")
        except Exception:
            raise Http404("照片暫時無法讀取")
        content_type = "image/png" if entry.photo_key.endswith(".png") else "image/jpeg"
        response = FileResponse(image, content_type=content_type)
        response["X-Content-Type-Options"] = "nosniff"
        response["Cache-Control"] = "private, no-store"
        response["Content-Security-Policy"] = "default-src 'none'; sandbox"
        return response
