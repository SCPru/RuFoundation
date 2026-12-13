from django.core.exceptions import ValidationError
from PIL import Image

from web.fields.avatars import MAX_AVATAR_SIDE, AvatarUpload


def _is_square_webp(source):
    with Image.open(source) as image:
        return image.format == 'WEBP' and image.width == image.height <= MAX_AVATAR_SIDE


def optimize_avatars(users, report_error, *, reencode_all=False):
    converted = restored = failed = 0
    with_avatars = users.exclude(avatar='').exclude(avatar__isnull=True)
    for user in with_avatars.iterator(chunk_size=200):
        avatar = user.avatar
        original = avatar.name
        try:
            with avatar.storage.open(original) as source:
                if not reencode_all and avatar.thumbnail_name and _is_square_webp(source):
                    if not avatar.storage.exists(avatar.thumbnail_name):
                        avatar.storage.save(avatar.thumbnail_name, AvatarUpload(source).thumbnail)
                        restored += 1
                    continue
                avatar.save(original, source, save=False)

            # The user may have changed their avatar during conversion.
            if users.filter(pk=user.pk, avatar=original).update(avatar=avatar.name):
                converted += 1
            else:
                avatar.delete(save=False)
        except (OSError, ValidationError, Image.DecompressionBombError) as exc:
            report_error(f'Пользователь {user.pk}: {exc}')
            failed += 1

    return converted, restored, failed
