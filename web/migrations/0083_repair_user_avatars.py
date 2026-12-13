import logging

from django.db import migrations

from web.controllers.avatars import optimize_avatars


def repair_avatars(apps, schema_editor):
    # Also runs on installations where 0082 finished with skipped uploads
    User = apps.get_model('web', 'User')
    users = User.objects.using(schema_editor.connection.alias)
    optimize_avatars(users, logging.warning)


class Migration(migrations.Migration):
    atomic = True

    dependencies = [
        ('web', '0082_square_user_avatars'),
    ]

    operations = [
        migrations.RunPython(repair_avatars, migrations.RunPython.noop),
    ]
