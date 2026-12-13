import logging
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
MAX_FRAMES = 300

logger = logging.getLogger(__name__)


def _webp(frames, durations, loop):
    output = BytesIO()
    frames[0].save(
        output, 'WEBP', quality=85, save_all=len(frames) > 1,
        append_images=frames[1:], duration=durations, loop=loop,
    )
    return output.getvalue()


def _read_frames(image, filename):
    frames, durations = [], []
    # A GIF can extend the canvas on later frames. WebP requires a single
    # canvas size, so use the initial logical screen for the whole animation
    canvas = image.size
    side = min(*canvas, MAX_AVATAR_SIDE)
    # Only treat animation formats as sequences, not e.g. multipage TIFF files
    animated_format = image.format in ('GIF', 'PNG', 'WEBP')
    sequence = ImageSequence.Iterator(image) if animated_format else [image]
    for frame in sequence:
        if len(frames) == MAX_FRAMES:
            logger.warning('Анимация аватара %r обрезана до первых %d кадров.', filename, MAX_FRAMES)
            break
        if frame.format == 'JPEG':
            frame.draft('RGB', (MAX_AVATAR_SIDE, MAX_AVATAR_SIDE))
        if animated_format and frame.size != canvas:
            frame = frame.crop((0, 0, *canvas))
        mode = 'RGBA' if frame.has_transparency_data else 'RGB'
        if frame.mode != mode:
            frame = frame.convert(mode)
        resized = ImageOps.fit(frame, (side, side), Image.Resampling.LANCZOS)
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
                frames, durations = _read_frames(image, getattr(source, 'name', None))
            super().__init__(_webp(frames, durations, loop), name=f'{uuid4().hex}.webp')
            thumbnails = [frame.resize(THUMBNAIL_SIZE, Image.Resampling.LANCZOS) for frame in frames]
            self.thumbnail = ContentFile(_webp(thumbnails, durations, loop))
        except (OSError, ValueError, OverflowError, SyntaxError, RuntimeError, Image.DecompressionBombError) as exc:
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
            return thumbnail_name(self.name)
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


def thumbnail_name(name):
    return name.removesuffix('.webp') + '.64.webp'
