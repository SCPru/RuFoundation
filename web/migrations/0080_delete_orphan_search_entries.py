import auto_prefetch
from django.db import migrations, models


def delete_orphans(apps, schema_editor):
    index = apps.get_model('web', 'ArticleSearchIndex')
    index.objects.using(schema_editor.connection.alias).filter(article_id__isnull=True).delete()


class Migration(migrations.Migration):
    dependencies = [('web', '0079_alter_settings_rating_visibility_mode')]

    operations = [
        migrations.RunPython(delete_orphans, migrations.RunPython.noop),
        migrations.AlterField(
            model_name='articlesearchindex',
            name='article',
            field=auto_prefetch.ForeignKey(on_delete=models.CASCADE, to='web.article', verbose_name='Статья'),
        ),
    ]
