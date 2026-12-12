from django.contrib.auth import get_user_model
from django.db import models
from django.urls import reverse

# Create your models here.

class Character(models.Model):

    name = models.CharField(max_length=255)
    slug = models.SlugField(max_length=255, unique=True, db_index=True)

    photo_neutral = models.ImageField(upload_to="photos/%Y/%m/%d/", default=None,
                              blank=True, null=True, verbose_name="Neutral emotion")
    photo_happy = models.ImageField(upload_to="photos/%Y/%m/%d/", default=None,
                                      blank=True, null=True, verbose_name="Happy emotion")
    photo_sad = models.ImageField(upload_to="photos/%Y/%m/%d/", default=None,
                                      blank=True, null=True, verbose_name="Sad emotion")
    photo_angry = models.ImageField(upload_to="photos/%Y/%m/%d/", default=None,
                                      blank=True, null=True, verbose_name="Angry emotion")
    photo_surprised = models.ImageField(upload_to="photos/%Y/%m/%d/", default=None,
                                      blank=True, null=True, verbose_name="Surprised emotion")
    photo_scared = models.ImageField(upload_to="photos/%Y/%m/%d/", default=None,
                                      blank=True, null=True, verbose_name="Scared emotion")
    photo_confused = models.ImageField(upload_to="photos/%Y/%m/%d/", default=None,
                                      blank=True, null=True, verbose_name="Confused emotion")
    photo_calm = models.ImageField(upload_to="photos/%Y/%m/%d/", default=None,
                                      blank=True, null=True, verbose_name="Calm emotion")
    photo_scheming = models.ImageField(upload_to="photos/%Y/%m/%d/", default=None,
                                      blank=True, null=True, verbose_name="Scheming emotion")

    description = models.TextField(blank=True) # було поле  content
    scenario = models.TextField(blank=True) #нове
    initial_message = models.TextField(blank=True) #нове
    chat_log_file = models.FileField(
        upload_to="chat_logs/%Y/%m/%d/",
        blank=True,
        null=True,
        verbose_name="Chat log file")

    is_default = models.BooleanField(default=False, verbose_name="Default character")  # <- нове поле


    creator_notes = models.TextField(blank=True) #нове
    # Character Card V2/V3 fields (see mainapp/cards.py), so imported cards keep everything
    personality = models.TextField(blank=True, verbose_name="Personality summary")
    example_dialogue = models.TextField(blank=True, verbose_name="Example dialogue")
    alternate_greetings = models.JSONField(default=list, blank=True)
    system_prompt = models.TextField(blank=True, verbose_name="Card's system prompt")
    post_history_instructions = models.TextField(blank=True, verbose_name="Card's post-history instructions")
    card_creator = models.CharField(max_length=255, blank=True, verbose_name="Card author")
    card_version = models.CharField(max_length=64, blank=True, verbose_name="Card version")
    # Whatever else the card carried (extensions, tags, source...), kept for export
    card_data = models.JSONField(default=dict, blank=True)
    time_create = models.DateTimeField(auto_now_add=True)
    time_update = models.DateTimeField(auto_now=True)

    worldbook = models.ForeignKey('Worldbook', on_delete=models.PROTECT, null=True, blank=True, related_name="characters")
    tags = models.ManyToManyField('TagPost', blank=True, related_name='tags')

    author=models.ForeignKey(get_user_model(), on_delete=models.SET_NULL,
                             related_name='characters', null=True, default=None)

    eleven_voice_char_id = models.CharField(max_length=128, blank=True)
    eleven_voice_narr_id = models.CharField(max_length=128, blank=True)
    eleven_voice_second_id = models.CharField(max_length=128, blank=True, verbose_name="2nd Character Voice ID")
    # Other people in this character's story with a voice of their own: {"Pantalone": "<voice id>"}
    voice_cast = models.JSONField(default=dict, blank=True)

    is_mult = models.BooleanField(default=False, verbose_name="Multi-Character Mode")
    # The second character of a two-character card (is_mult): who the second set of pictures shows
    second_name = models.CharField(max_length=100, blank=True, default="", verbose_name="Second character's name")
    # The card kept as sections (mainapp/card_sections.py); the description is composed from them. Empty: an
    # old-style card, one text box (an "Upgrade this card" button sorts it)
    sections = models.JSONField(default=dict, blank=True)
    # More mood pictures than the nine fields above (mainapp/sprites.py): {"first": {emotion: path}, "second": {...}}
    extra_sprites = models.JSONField(default=dict, blank=True)
    sprite_originals = models.JSONField(default=dict, blank=True)  # {sprite name: file path before its cut-out}
    side_story = models.ForeignKey("Story", on_delete=models.CASCADE, null=True, blank=True, related_name="side_characters")
    # ↑ a side character Bulba made for one story: plays in its scenes, stays out of the library and the phone
    # 👗 Other sets of its chat pictures (an AU, another scenario), picked per chat (see mainapp/outfits.py)
    outfits = models.JSONField(default=dict, blank=True)
    # Which story trackers are on for this character, custom fields and layout (see mainapp/trackers.py)
    tracker_config = models.JSONField(default=dict, blank=True)
    # The character's look: {"bg": url, "music": {"url", "name"}, "dialogue_color": "#rrggbb" or "preset"}.
    # A chat opens with these unless it picked its own background or music.
    theme = models.JSONField(default=dict, blank=True)
    # Messenger (Telegram-style app) profile: Modern AU or texting scenario, @handle, bio, texting habits, stories
    messenger_profile = models.JSONField(default=dict, blank=True)

    photo_second_neutral = models.ImageField(upload_to="photos/%Y/%m/%d/", default=None, blank=True, null=True)
    photo_second_happy = models.ImageField(upload_to="photos/%Y/%m/%d/", default=None, blank=True, null=True)
    photo_second_sad = models.ImageField(upload_to="photos/%Y/%m/%d/", default=None, blank=True, null=True)
    photo_second_angry = models.ImageField(upload_to="photos/%Y/%m/%d/", default=None, blank=True, null=True)
    photo_second_surprised = models.ImageField(upload_to="photos/%Y/%m/%d/", default=None, blank=True, null=True)
    photo_second_scared = models.ImageField(upload_to="photos/%Y/%m/%d/", default=None, blank=True, null=True)
    photo_second_confused = models.ImageField(upload_to="photos/%Y/%m/%d/", default=None, blank=True, null=True)
    photo_second_calm = models.ImageField(upload_to="photos/%Y/%m/%d/", default=None, blank=True, null=True)
    photo_second_scheming = models.ImageField(upload_to="photos/%Y/%m/%d/", default=None, blank=True, null=True)

    def __str__(self):
        return self.name

    class Meta:
        ordering = ['-time_create']
        indexes = [
            models.Index(fields=["-time_create"])
        ]

    def get_absolute_url(self):
        return reverse('character', kwargs={'slug': self.slug})


class TagPost(models.Model):
    tag = models.CharField(max_length=100, db_index=True)
    slug = models.SlugField(max_length=255, unique=True, db_index=True)

    def __str__(self):
        return self.tag

    def get_absolute_url(self):
        return reverse('tag', kwargs={'tag_slug': self.slug})

class Worldbook(models.Model):
    title = models.CharField(max_length=255)
    slug = models.SlugField(max_length=255, unique=True, db_index=True)
    description = models.TextField(blank=True)
    json_file = models.FileField(upload_to='worldbooks_json/', blank=True, null=True)  # нове поле
    time_create = models.DateTimeField(auto_now_add=True)
    time_update = models.DateTimeField(auto_now=True)
    author = models.ForeignKey(get_user_model(), on_delete=models.SET_NULL,
                               related_name='worldbooks', null=True, default=None)

    def __str__(self):
        return self.title

    class Meta:
        ordering = ['-time_create']
        indexes = [
            models.Index(fields=["-time_create"])
        ]

    def get_absolute_url(self):
        return reverse('worldbook_detail', kwargs={'slug': self.slug})

class UploadsFiles(models.Model):
    file = models.FileField(upload_to='uploads_model')



from django.db import models
from django.contrib.auth import get_user_model

class ChatSettings(models.Model):
    json_file = models.FileField(upload_to='settings_json/', blank=True, null=True)
    # Sampler on/off switches and values for the main chat (see mainapp/samplers.py)
    samplers = models.JSONField(default=dict, blank=True)
    # How chats look: {"dialogue_color": "#e594f2" or "preset" (leave colouring to the preset)}
    appearance = models.JSONField(default=dict, blank=True)
    # The user's own text rules, run with every preset (see mainapp/regex_rules.py)
    regex = models.JSONField(default=list, blank=True)
    # What Bulba Watch learned about them: taste, habits they don't mind, their usual reply pace (bulba/watch.py)
    watch = models.JSONField(default=dict, blank=True)
    author = models.OneToOneField(
        get_user_model(),
        on_delete=models.SET_NULL,
        related_name='settings',
        null=True,
        default=None
    )

    def __str__(self):
        return f"Settings for {self.author}" if self.author else "Orphaned settings"


from django.db import models

class CharacterTemplate(models.Model):
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    scenario = models.TextField(blank=True)
    initial_message = models.TextField(blank=True)

    photo_neutral = models.ImageField(upload_to="templates/%Y/%m/%d/", blank=True, null=True)
    photo_happy = models.ImageField(upload_to="templates/%Y/%m/%d/", blank=True, null=True)
    photo_sad = models.ImageField(upload_to="templates/%Y/%m/%d/", blank=True, null=True)
    photo_angry = models.ImageField(upload_to="templates/%Y/%m/%d/", blank=True, null=True)
    photo_surprised = models.ImageField(upload_to="templates/%Y/%m/%d/", blank=True, null=True)
    photo_scared = models.ImageField(upload_to="templates/%Y/%m/%d/", blank=True, null=True)
    photo_confused = models.ImageField(upload_to="templates/%Y/%m/%d/", blank=True, null=True)
    photo_calm = models.ImageField(upload_to="templates/%Y/%m/%d/", blank=True, null=True)
    photo_scheming = models.ImageField(upload_to="templates/%Y/%m/%d/", blank=True, null=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.name


class Preset(models.Model):
    """A prompt preset (blocks, samplers, utility prompts). One per user is active. See mainapp/presets.py."""
    user = models.ForeignKey(get_user_model(), on_delete=models.CASCADE, related_name="presets")
    name = models.CharField(max_length=200)
    data = models.JSONField(default=dict, blank=True)
    is_active = models.BooleanField(default=False)
    time_create = models.DateTimeField(auto_now_add=True)
    time_update = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["user", "name"], name="unique_preset_name_per_user")]

    def __str__(self):
        return self.name


class Chat(models.Model):
    """One conversation with a character. A character can have many; branches point to their parent."""
    character = models.ForeignKey('Character', on_delete=models.CASCADE, related_name="chats")
    title = models.CharField(max_length=200, default="Chat")
    log_file = models.FileField(upload_to="chat_logs/", blank=True, null=True)
    parent = models.ForeignKey('self', on_delete=models.SET_NULL, null=True, blank=True, related_name="branches")
    branch_point = models.PositiveIntegerField(null=True, blank=True, help_text="Messages copied from the parent")
    # Bulba Watch in this chat: what it read and noticed (see mainapp/bulba/watch.py)
    watch = models.JSONField(default=dict, blank=True)
    time_create = models.DateTimeField(auto_now_add=True)
    time_update = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-time_update"]

    def __str__(self):
        return f"{self.character.name}: {self.title}"


class BulbaSession(models.Model):
    """One conversation with Bulba, the setup assistant (see mainapp/bulba/)."""
    user = models.ForeignKey(get_user_model(), on_delete=models.CASCADE, related_name="bulba_sessions")
    target_model = models.CharField(max_length=64, help_text="Model profile id the user will chat with")
    # "setup": the first-run setup; "chat": helping with one chat (opened from the chat page)
    mode = models.CharField(max_length=16, default="setup")
    chat = models.ForeignKey("Chat", on_delete=models.CASCADE, null=True, blank=True, related_name="bulba_sessions")
    # "texting": helping with one messenger chat (opened from the Screen Hub's chat header)
    thread = models.ForeignKey("MessengerThread", on_delete=models.CASCADE, null=True, blank=True, related_name="bulba_sessions")
    # In setup: an existing character the user asked Bulba to work on (its card and lorebook)
    focus = models.ForeignKey("Character", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    stage = models.CharField(max_length=32, default="extras")
    messages = models.JSONField(default=list, blank=True, help_text="Conversation as sent to Bulba's model")
    events = models.JSONField(default=list, blank=True, help_text="What the page shows")
    preferences = models.JSONField(default=list, blank=True)
    proposals = models.JSONField(default=list, blank=True)
    spent = models.FloatField(default=0.0, help_text="USD, as reported by OpenRouter")
    budget = models.FloatField(default=5.0, help_text="USD per session")
    activity = models.CharField(max_length=200, blank=True, help_text="What Bulba is doing right now, for the page")
    active = models.BooleanField(default=True)
    time_create = models.DateTimeField(auto_now_add=True)
    time_update = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-time_update"]


class TomatoScore(models.Model):
    """🍅 Tomatoes thrown at chats and Bulba while waiting (the Pit's own field and the splat wall don't count here).
    This is what the leaderboard ranks and, later, what pays for spins. The rest of the tomato progress (total
    thrown, skins, achievements) stays in ChatSettings.appearance["tomatoes"] (views.tomato_state)."""
    user = models.OneToOneField(get_user_model(), on_delete=models.CASCADE, related_name="tomato_score")
    wild = models.PositiveIntegerField(default=0, db_index=True)    # chat + Bulba throws, all time
    on_board = models.BooleanField(default=False)                   # they chose to be on the leaderboard
    synced_at = models.DateTimeField(null=True, blank=True)         # the last sync (for the throwing-speed limit)
    day = models.DateField(null=True, blank=True)                   # the day `day_wild` counts (UTC)
    day_wild = models.PositiveIntegerField(default=0)               # chat + Bulba throws counted that day
    month = models.CharField(max_length=7, blank=True, default="")  # 🏆 the month `month_wild` counts ("2026-12", London)
    month_wild = models.PositiveIntegerField(default=0, db_index=True)  # chat + Bulba throws that month: the leaderboard
    machine = models.JSONField(default=dict, blank=True)            # 🎰 the Sauce-o-Matic (mainapp/tomato_machine.py)
    garden = models.JSONField(default=dict, blank=True)             # 🌻 the garden (mainapp/tomato_garden.py)

    def __str__(self):
        return f"{self.user}: {self.wild} tomatoes"


class TomatoMonth(models.Model):
    """🏆 A leaderboard month that's over: its top three were given their free pulls (once; mainapp/tomatoes.py)."""
    month = models.CharField(max_length=7, unique=True)
    winners = models.JSONField(default=list, blank=True)  # [{"place", "user_id", "name", "wild", "pulls"}]
    settled_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Tomato month {self.month}"


class TomatoArt(models.Model):
    """🖼 A splat wall saved to the gallery. Kept as the splats themselves, never as an uploaded picture, so a
    shared piece can only ever be vegetables on a wall (mainapp/tomatoes.py clean_art; drawn by splat_art.js)."""
    user = models.ForeignKey(get_user_model(), on_delete=models.CASCADE, related_name="tomato_art")
    title = models.CharField(max_length=60, blank=True)
    bg = models.CharField(max_length=60, default="night")
    splats = models.JSONField(default=list, blank=True)
    shared = models.BooleanField(default=False, db_index=True)   # in everyone's gallery
    likes = models.ManyToManyField(get_user_model(), related_name="liked_tomato_art", blank=True)
    created = models.DateTimeField(auto_now_add=True)
    updated = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created",)

    def __str__(self):
        return f"{self.title or 'Untitled'} by {self.user}"


class MessengerThread(models.Model):
    """One 1-on-1 or group chat inside the Screen Hub's Telegram Messenger (see mainapp/messenger.py)."""
    user = models.ForeignKey(get_user_model(), on_delete=models.CASCADE, related_name="messenger_threads")
    title = models.CharField(max_length=200, blank=True)
    is_group = models.BooleanField(default=False)
    characters = models.ManyToManyField("Character", related_name="messenger_threads", blank=True)
    data = models.JSONField(default=dict, blank=True)
    pinned = models.BooleanField(default=False)
    created = models.DateTimeField(auto_now_add=True)
    updated = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-pinned", "-updated")

    def __str__(self):
        return self.title or f"Messenger #{self.pk}"


class ScreenEntry(models.Model):
    """A persisted mini-app record, isolated to one user's one story/chat."""
    owner = models.ForeignKey(get_user_model(), on_delete=models.CASCADE, related_name="screen_entries")
    thread = models.ForeignKey(MessengerThread, on_delete=models.CASCADE, related_name="screen_entries")
    kind = models.CharField(max_length=16, choices=[(v, v) for v in ("document", "mail", "event", "track", "call", "listen")])
    title = models.CharField(max_length=200)
    body = models.TextField(blank=True)
    data = models.JSONField(default=dict, blank=True)
    revision = models.PositiveIntegerField(default=1)
    created = models.DateTimeField(auto_now_add=True)
    updated = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-updated", "-pk")
        indexes = [models.Index(fields=["owner", "thread", "kind"], name="screen_owner_thread_kind")]


class ScreenDocumentProposal(models.Model):
    document = models.ForeignKey(ScreenEntry, on_delete=models.CASCADE, related_name="proposals")
    base_revision = models.PositiveIntegerField()
    before = models.TextField()
    after = models.TextField()
    character_slug = models.CharField(max_length=255)
    character_name = models.CharField(max_length=255)
    status = models.CharField(max_length=12, default="pending")
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-pk",)


class PulseReminder(models.Model):
    event = models.OneToOneField(ScreenEntry, on_delete=models.CASCADE, related_name="pulse_reminder")
    event_revision = models.PositiveIntegerField()
    due_at = models.DateTimeField(db_index=True)
    clock = models.CharField(max_length=8, default="real")
    enabled = models.BooleanField(default=False, db_index=True)
    delivered_at = models.DateTimeField(null=True, blank=True)
    checked_at = models.DateTimeField(null=True, blank=True)
    fingerprint = models.CharField(max_length=64)


class EpisodeLook(models.Model):
    """One outfit for visual-novel episodes: a set of cut-out mood pictures all edited from one base picture.

    Separate from the chat page's stage sprites and from the phone's pictures. `character` empty = the user's
    own persona. `setting` is "canon" or "modern", after how the episode was entered. `moods` holds
    {mood: {"raw": path on a flat background, "cut": transparent path or ""}}; "neutral" is the base.
    """
    author = models.ForeignKey(get_user_model(), on_delete=models.CASCADE, related_name="episode_looks")
    character = models.ForeignKey(Character, on_delete=models.CASCADE, null=True, blank=True, related_name="episode_looks")
    setting = models.CharField(max_length=10, default="canon")
    name = models.CharField(max_length=60)
    outfit = models.TextField(blank=True)
    key_colour = models.CharField(max_length=10, default="green")
    moods = models.JSONField(default=dict, blank=True)
    parent = models.ForeignKey("self", on_delete=models.SET_NULL, null=True, blank=True, related_name="variants")
    identity = models.JSONField(default=dict, blank=True)  # what Bulba saw in the reference picture
    review = models.JSONField(default=dict, blank=True)    # Bulba's check of the drawn neutral picture
    model = models.CharField(max_length=80, blank=True)    # the picture model that draws this look ("" = the app's default)
    mood_notes = models.JSONField(default=dict, blank=True)  # {mood: how THIS person shows it}, from Bulba, editable
    cost = models.FloatField(default=0)                    # what drawing this look has cost so far, as reported
    trial = models.BooleanField(default=False)             # drawn to compare picture models; kept out of episodes until kept
    created = models.DateTimeField(auto_now_add=True)
    updated = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-updated",)


class EpisodePlace(models.Model):
    """A place drawn for an episode and kept, so it looks the same the next time the story goes there.

    `card` is the place written out (layout, light, objects); the picture is drawn from it once.
    """
    author = models.ForeignKey(get_user_model(), on_delete=models.CASCADE, related_name="episode_places")
    name = models.CharField(max_length=120)
    card = models.TextField(blank=True)
    setting = models.CharField(max_length=10, default="canon")
    image = models.CharField(max_length=300)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created",)


class Story(models.Model):
    """A long-form visual-novel story, started from scratch: its cast (with side characters made for it), who the
    user is in it, the world written down as it grows (the bible), and Bulba's arc, hidden unless the user asks."""
    author = models.ForeignKey(get_user_model(), on_delete=models.CASCADE, related_name="stories")
    title = models.CharField(max_length=160)
    premise = models.TextField(blank=True)
    setting = models.CharField(max_length=10, default="canon")  # canon, modern or original
    tone = models.CharField(max_length=300, blank=True)
    persona = models.JSONField(default=dict, blank=True)  # {"mode": "usual"} or {"mode": "story", "name", "description"}
    cast = models.ManyToManyField(Character, blank=True, related_name="stories")
    arc = models.JSONField(default=dict, blank=True)    # {"chapters": [{"title", "goal", "beats", "ends_when"}], "ending", "at"}
    show_arc = models.BooleanField(default=False)
    bible = models.JSONField(default=dict, blank=True)  # {"world", "relations", "threads", "timeline"}
    style = models.JSONField(default=dict, blank=True)  # balance, length, write_out, interaction and authoring modes
    status = models.CharField(max_length=10, default="playing")  # playing, ended
    # "episodes": every scene starts from a casting sheet, short turns with choices. "roleplay": only the first scene
    # is cast; the user writes paragraphs and gets about as much back, and the story flows on without planning
    mode = models.CharField(max_length=10, default="episodes")
    # who the user plays when it's someone for this story: a hidden character of the story, so they get looks of
    # their own drawn from the description (their usual persona's pictures aren't them)
    player = models.ForeignKey("Character", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created = models.DateTimeField(auto_now_add=True)
    updated = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-updated",)


class StoryScene(models.Model):
    """One finished scene of a story: kept whole, so it can be reread and its facts carried forward."""
    story = models.ForeignKey(Story, on_delete=models.CASCADE, related_name="scenes")
    number = models.PositiveIntegerField(default=1)
    chapter = models.PositiveIntegerField(default=1)
    episode_id = models.CharField(max_length=40, blank=True)  # the episode it was played as (finishing it again updates it)
    title = models.CharField(max_length=160, blank=True)
    place = models.CharField(max_length=160, blank=True)
    summary = models.TextField(blank=True)
    beats = models.JSONField(default=list, blank=True)
    cg_url = models.CharField(max_length=300, blank=True)
    cost = models.FloatField(default=0)
    chapter_card = models.JSONField(default=dict, blank=True)  # set on the scene that closed a chapter
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("number",)
