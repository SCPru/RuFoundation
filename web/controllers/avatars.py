from contextlib import ExitStack
from hashlib import sha256

from django.core.exceptions import ValidationError
from django.db import transaction
from PIL import Image

from web.fields.avatars import AVATAR_DIR, MAX_AVATAR_SIDE, MAX_FRAMES, AvatarUpload, thumbnail_name


def _is_optimized(source):
    with Image.open(source) as image:
        return (
            image.format == 'WEBP'
            and image.width == image.height <= MAX_AVATAR_SIDE
            and image.n_frames <= MAX_FRAMES
        )


def _save_file(storage, name, content, cleanup):
    # A previous process may have been killed after writing the file but
    # before committing the database transaction. Never overwrite another file
    if storage.exists(name):
        with storage.open(name) as existing:
            if existing.read() == content.file.getvalue():
                return
        raise FileExistsError(name)
    saved = storage.save(name, content)
    cleanup.callback(storage.delete, saved)
    if saved != name:
        raise FileExistsError(name)


def _convert(user, users, cleanup):
    avatar = user.avatar
    storage = avatar.storage
    original = avatar.name
    with storage.open(original) as source:
        if avatar.thumbnail_name and _is_optimized(source):
            if storage.exists(avatar.thumbnail_name):
                return
            thumbnail = AvatarUpload(source).thumbnail
            _save_file(storage, avatar.thumbnail_name, thumbnail, cleanup)
            return 'restored'
        upload = AvatarUpload(source)

    # Stable, per-user names make a retry safe even after a hard interruption
    digest = sha256(f'{user.pk}:{original}:'.encode())
    digest.update(upload.file.getvalue())
    digest.update(upload.thumbnail.file.getvalue())
    name = f'{AVATAR_DIR}/{digest.hexdigest()}.webp'
    with ExitStack() as pair:
        _save_file(storage, name, upload, pair)
        _save_file(storage, thumbnail_name(name), upload.thumbnail, pair)
        if users.filter(pk=user.pk, avatar=original).update(avatar=name):
            cleanup.enter_context(pair.pop_all())
            return 'converted'


def optimize_avatars(users, report_error):
    converted = restored = failed = 0
    with_avatars = users.exclude(avatar='').exclude(avatar__isnull=True)
    # A database rollback alone cannot undo file creation
    with ExitStack() as cleanup:
        with transaction.atomic(using=users.db):
            for user in with_avatars.iterator(chunk_size=200):
                try:
                    result = _convert(user, users, cleanup)
                    if result == 'converted':
                        converted += 1
                    elif result == 'restored':
                        restored += 1
                except (FileNotFoundError, ValidationError, Image.UnidentifiedImageError, Image.DecompressionBombError) as exc:
                    report_error(f'Пользователь {user.pk} ({user.avatar.name}): {exc.__cause__ or exc}')
                    failed += 1
        cleanup.pop_all()

    return converted, restored, failed
