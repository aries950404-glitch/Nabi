
from django.urls import path

from .views import (
    RoomsAPIView,
    EntriesAPIView,
    EntryPhotoView,
    RoomCreateView,
    RoomDetailView,
    RoomListView,
    EntryCreateView,
    EntryUpdateView,
    EntryDeleteView,
    NextVisitUpdateView,
    NextVisitClearView,
)

app_name = "teeth"

urlpatterns = [
    path("rooms/<int:room_id>/entries/<int:entry_id>/photo/", EntryPhotoView.as_view(), name="entry-photo"),
    path("api/rooms/", RoomsAPIView.as_view(), name="rooms-api"),
    path("api/rooms/<int:room_id>/entries/", EntriesAPIView.as_view(), name="entries-api"),
    path(
        "",
        RoomListView.as_view(),
        name="room-list",
    ),

    path(
        "rooms/create/",
        RoomCreateView.as_view(),
        name="room-create",
    ),

    path(
        "rooms/<int:room_id>/",
        RoomDetailView.as_view(),
        name="room-detail",
    ),

    path(
        "rooms/<int:room_id>/entries/create/",
        EntryCreateView.as_view(),
        name="entry-create",
    ),

    path(
        "rooms/<int:room_id>/entries/<int:entry_id>/edit/",
        EntryUpdateView.as_view(),
        name="entry-edit",
    ),

    path(
        "rooms/<int:room_id>/entries/<int:entry_id>/delete/",
        EntryDeleteView.as_view(),
        name="entry-delete",
    ),

    path(
        "rooms/<int:room_id>/next-visit/",
        NextVisitUpdateView.as_view(),
        name="next-visit-edit", 
    ),

    path(
        "rooms/<int:room_id>/next-visit/clear/",
        NextVisitClearView.as_view(),
        name="next-visit-clear",
    ),

]
