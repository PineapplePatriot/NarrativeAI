"""Characters whose address held characters a page address can't (an email login's @ and dots, from before
cards.character_slug): every page listing them failed. Each gets a valid, unique address; the Screen's document
proposals that name it follow."""
import re

from django.db import migrations
from django.utils.text import slugify

SAFE = re.compile(r"^[-a-zA-Z0-9_]+$")


def fix(apps, schema_editor):
    Character = apps.get_model("mainapp", "Character")
    Proposal = apps.get_model("mainapp", "ScreenDocumentProposal")
    for c in Character.objects.all().only("id", "slug", "name", "author_id"):
        if SAFE.match(c.slug or ""):
            continue
        owner = c.slug.split("@")[0] if "@" in (c.slug or "") else ""
        base = slugify(f"{owner}-{c.name}") or slugify(c.name) or f"character-{c.pk}"
        new, n = base, 2
        while Character.objects.filter(slug=new).exclude(pk=c.pk).exists():
            new, n = f"{base}-{n}", n + 1
        Proposal.objects.filter(character_slug=c.slug).update(character_slug=new)
        Character.objects.filter(pk=c.pk).update(slug=new)


class Migration(migrations.Migration):
    dependencies = [("mainapp", "0048_look_cost_trial")]
    operations = [migrations.RunPython(fix, migrations.RunPython.noop)]
