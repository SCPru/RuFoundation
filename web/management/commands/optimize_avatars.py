from django.core.management.base import BaseCommand

from web.controllers.avatars import optimize_avatars
from web.models.users import User


class Command(BaseCommand):
    help = 'Конвертирует старые аватары в квадратные WebP и восстанавливает недостающие миниатюры.'

    def handle(self, *args, **options):
        converted, restored, failed = optimize_avatars(User.objects.all(), self.stderr.write)
        self.stdout.write(f'Обработано аватаров: {converted}, восстановлено миниатюр: {restored}, ошибок: {failed}.')
