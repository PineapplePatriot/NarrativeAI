from django.db import migrations


def ungroup(apps, schema_editor):
    """A chat with one person is a chat, even if it was named when it was made (it used to become a 'group')."""
    MessengerThread = apps.get_model("mainapp", "MessengerThread")
    for thread in MessengerThread.objects.filter(is_group=True).prefetch_related("characters"):
        if thread.characters.count() == 1:
            data = dict(thread.data or {})
            data.pop("group_mode", None)
            thread.is_group = False
            thread.data = data
            thread.save(update_fields=["is_group", "data"])


class Migration(migrations.Migration):
    dependencies = [("mainapp", "0051_story_mode_player")]
    operations = [migrations.RunPython(ungroup, migrations.RunPython.noop)]
