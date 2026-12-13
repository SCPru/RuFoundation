import web.fields.avatars
from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('web', '0080_delete_orphan_search_entries'),
    ]

    operations = [
        migrations.AlterField(
            model_name='user',
            name='avatar',
            field=web.fields.avatars.AvatarField(blank=True, null=True, upload_to='-/users/avatars', verbose_name='Аватар'),
        ),
    ]
