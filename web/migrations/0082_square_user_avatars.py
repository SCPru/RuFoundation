import logging

from django.db import migrations

from web.controllers.avatars import optimize_avatars


def reencode_avatars(apps, schema_editor):
    User = apps.get_model('web', 'User')
    users = User.objects.using(schema_editor.connection.alias)
    optimize_avatars(users, logging.warning, reencode_all=True)


class Migration(migrations.Migration):
    atomic = False

    dependencies = [
        ('web', '0081_alter_user_avatar'),
    ]

    operations = [
        migrations.RunPython(reencode_avatars, migrations.RunPython.noop),
    ]
