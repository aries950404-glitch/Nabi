"""Invalidate private list pages only after a successful Room transaction."""
from functools import partial

from django.db import transaction
from django.db.models.signals import pre_save, post_save, post_delete
from django.dispatch import receiver

from . import room_cache
from .models import Room


@receiver(pre_save, sender=Room, dispatch_uid='teeth.room_cache.previous_owner')
def remember_previous_owner(sender, instance, raw=False, using='default', **kwargs):
    if raw:
        return
    instance._room_cache_previous_owner_id = (
        sender.objects.using(using).filter(pk=instance.pk)
        .values_list('owner_id', flat=True).first()
        if instance.pk is not None else None
    )


@receiver(post_save, sender=Room, dispatch_uid='teeth.room_cache.saved')
def invalidate_saved_room(sender, instance, raw=False, using='default', **kwargs):
    if raw:
        return
    owners = {instance.owner_id, getattr(instance, '_room_cache_previous_owner_id', None)}
    for owner_id in owners - {None}:
        transaction.on_commit(partial(room_cache.invalidate_room_list, owner_id), using=using)


@receiver(post_delete, sender=Room, dispatch_uid='teeth.room_cache.deleted')
def invalidate_deleted_room(sender, instance, using='default', **kwargs):
    transaction.on_commit(partial(room_cache.invalidate_room_list, instance.owner_id), using=using)

from .models import Game
from .photos import remove_photo

@receiver(post_delete, sender=Game, dispatch_uid="teeth.visit_photo.deleted")
def delete_visit_photo(sender, instance, using="default", **kwargs):
    if instance.photo_key:
        transaction.on_commit(partial(remove_photo, instance.photo_key), using=using)
