from io import BytesIO
from uuid import uuid4

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.db import models
from django.db.models.fields.files import ImageFieldFile
from django.utils.encoding import filepath_to_uri
from PIL import Image, ImageOps, ImageSequence


# Both files are served through the existing symlinks/- -> ../- directory link
AVATAR_DIR = '-/users/avatars'
MAX_AVATAR_SIDE = 512
THUMBNAIL_SIZE = (64, 64)


def _webp(frames, durations, loop):
    output = BytesIO()
    frames[0].save(
        output, 'WEBP', quality=85, save_all=len(frames) > 1,
        append_images=frames[1:], duration=durations, loop=loop,
    )
    return output.getvalue()


def _read_frames(image):
    frames, durations = [], []
    pixels = 0
    # Only treat animation formats as sequences, not e.g. multipage TIFF files
    sequence = ImageSequence.Iterator(image) if image.format in ('GIF', 'PNG', 'WEBP') else [image]
    for frame in sequence:
        # Bound total decoding work and the memory held by animated WebP
        pixels += frame.width * frame.height
        if pixels > 50_000_000 or len(frames) >= 200:
            raise ValidationError('Аватар должен содержать не более 200 кадров и 50 мегапикселей суммарно.')
        if frame.format == 'JPEG':
            frame.draft('RGB', (MAX_AVATAR_SIDE, MAX_AVATAR_SIDE))
        side = min(frame.width, frame.height, MAX_AVATAR_SIDE)
        converted = frame.convert('RGBA' if frame.has_transparency_data else 'RGB')
        resized = ImageOps.fit(converted, (side, side), Image.Resampling.LANCZOS)
        ImageOps.exif_transpose(resized, in_place=True)
        resized.info.clear()
        frames.append(resized)
        durations.append(frame.info.get('duration', 100))
    return frames, durations


class AvatarUpload(ContentFile):
    """Prepare both sizes during form validation or on a direct model upload."""

    def __init__(self, source):
        try:
            with Image.open(source) as image:
                loop = image.info.get('loop', 0)
                frames, durations = _read_frames(image)
            super().__init__(_webp(frames, durations, loop), name=f'{uuid4().hex}.webp')
            thumbnails = [frame.resize(THUMBNAIL_SIZE, Image.Resampling.LANCZOS) for frame in frames]
            self.thumbnail = ContentFile(_webp(thumbnails, durations, loop))
        except (OSError, ValueError, OverflowError, SyntaxError, Image.DecompressionBombError) as exc:
            raise ValidationError('Не удалось обработать изображение аватара.') from exc


class AvatarFile(ImageFieldFile):
    @property
    def url(self):
        self._require_file()
        return '/local--files/' + filepath_to_uri(self.name)

    @property
    def thumbnail_name(self):
        # Legacy uploads are flat files in -/users. Avoid a stat per rendered user
        if self.name and self.name.startswith(AVATAR_DIR + '/'):
            return self.name.removesuffix('.webp') + '.64.webp'
        return None

    @property
    def thumbnail_url(self):
        if name := self.thumbnail_name:
            return '/local--files/' + name
        return self.url

    def save(self, name, content, save=True):
        if not isinstance(content, AvatarUpload):
            content = AvatarUpload(content)
        super().save(content.name, content, save=False)
        try:
            self.storage.save(self.thumbnail_name, content.thumbnail)
        except Exception:
            self.storage.delete(self.name)
            raise
        if save:
            self.instance.save()

    def delete(self, save=True):
        if self.thumbnail_name:
            self.storage.delete(self.thumbnail_name)
        super().delete(save)


class AvatarField(models.ImageField):
    attr_class = AvatarFile

    def clean(self, value, model_instance):
        avatar = super().clean(value, model_instance)
        if avatar and not avatar._committed and not isinstance(avatar.file, AvatarUpload):
            avatar.file = AvatarUpload(avatar.file)
        return avatar
