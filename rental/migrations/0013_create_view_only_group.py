from django.db import migrations


def create_view_only_group(apps, schema_editor):
    Group = apps.get_model('auth', 'Group')
    Group.objects.get_or_create(name='View Only')


def remove_view_only_group(apps, schema_editor):
    Group = apps.get_model('auth', 'Group')
    Group.objects.filter(name='View Only').delete()


class Migration(migrations.Migration):

    dependencies = [
        ('rental', '0012_alter_payment_note'),
    ]

    operations = [
        migrations.RunPython(create_view_only_group, remove_view_only_group),
    ]
