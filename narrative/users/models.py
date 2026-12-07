import os
from django.contrib.auth.models import AbstractUser
from django.db import models

from .secret_fields import EncryptedCharField

# Create your models here.
class User(AbstractUser):
    # Reserved for the bilingual workflow. Existing accounts retain their current generation behavior.
    display_language = models.CharField(max_length=16, default="en")
    name = models.CharField(max_length=30, blank=True, verbose_name="First name")
    date_birth = models.DateTimeField(blank=True, null=True, verbose_name="Date of birth")
    photo = models.ImageField(
        upload_to="users/%Y/%m/%d/",
        blank=True,
        null=True,
        verbose_name="Photo"
    )
    persona_name = models.CharField(max_length=256, blank=True, default=None, null=True, verbose_name="Persona name")
    persona_description = models.TextField(blank=True, default=None, null=True)
    # Pictures of their persona for the chat scene, one per mood (like a character's sprites)
    persona_sprite_originals = models.JSONField(default=dict, blank=True)  # {sprite name: file path before its cut-out}
    persona_photo_neutral = models.ImageField(upload_to="personas/%Y/%m/%d/", blank=True, null=True)
    persona_photo_happy = models.ImageField(upload_to="personas/%Y/%m/%d/", blank=True, null=True)
    persona_photo_sad = models.ImageField(upload_to="personas/%Y/%m/%d/", blank=True, null=True)
    persona_photo_angry = models.ImageField(upload_to="personas/%Y/%m/%d/", blank=True, null=True)
    persona_photo_surprised = models.ImageField(upload_to="personas/%Y/%m/%d/", blank=True, null=True)
    persona_photo_scared = models.ImageField(upload_to="personas/%Y/%m/%d/", blank=True, null=True)
    persona_photo_confused = models.ImageField(upload_to="personas/%Y/%m/%d/", blank=True, null=True)
    persona_photo_calm = models.ImageField(upload_to="personas/%Y/%m/%d/", blank=True, null=True)
    persona_photo_scheming = models.ImageField(upload_to="personas/%Y/%m/%d/", blank=True, null=True)
    # Pressed "I've filled it in" on the tester feedback form (static/js/feedback.js): no more reminders
    feedback_done = models.BooleanField(default=False)
    # Confirmed by the emailed link (users/verification.py). Sign-up sets it False while verification is on;
    # accounts from before, and ones made by hand or for the demo, count as confirmed.
    email_verified = models.BooleanField(default=True)

    def __str__(self):
        return self.username


class ApiConfig(models.Model):
    """Non-chat service keys. AI chat keys live in ConnectionProfile."""
    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name="api_config"
    )
    eleven_key = EncryptedCharField(max_length=512, blank=True)  # stored encrypted (users/secret_fields.py)
    youtube_key = EncryptedCharField(max_length=512, blank=True)  # 🎵 YouTube Data API: song search in Wave (optional)

    def __str__(self):
        return f"API config for {self.user.username}"


class ConnectionProfile(models.Model):
    """One AI connection: where to send requests, with which key and model."""
    PROVIDER_OPENROUTER = "openrouter"
    PROVIDER_NANOGPT = "nanogpt"
    PROVIDER_CUSTOM = "openai_compatible"
    PROVIDERS = [
        (PROVIDER_OPENROUTER, "OpenRouter"),
        (PROVIDER_NANOGPT, "NanoGPT"),
        (PROVIDER_CUSTOM, "OpenAI-compatible (custom URL)"),
    ]
    # Hosted catalogues where the app's own model names work (NanoGPT's are matched to its list: mainapp/nanogpt.py)
    HOSTED = (PROVIDER_OPENROUTER, PROVIDER_NANOGPT)
    # NARRATIVE_OPENROUTER_URL points the app at a stand-in server for local testing; leave it unset normally
    OPENROUTER_URL = os.environ.get("NARRATIVE_OPENROUTER_URL") or "https://openrouter.ai/api/v1"
    NANOGPT_URL = os.environ.get("NARRATIVE_NANOGPT_URL") or "https://nano-gpt.com/api/v1"

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="connection_profiles")
    name = models.CharField(max_length=100)
    provider = models.CharField(max_length=32, choices=PROVIDERS, default=PROVIDER_OPENROUTER)
    base_url = models.CharField(max_length=512, blank=True, help_text="Only for custom providers")
    api_key = EncryptedCharField(max_length=1024, blank=True)  # stored encrypted (users/secret_fields.py)
    model = models.CharField(max_length=256)
    time_create = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["time_create"]
        constraints = [models.UniqueConstraint(fields=["user", "name"], name="unique_profile_name_per_user")]

    def __str__(self):
        return f"{self.name} ({self.model})"

    @property
    def api_url(self):
        if self.provider == self.PROVIDER_OPENROUTER:
            return self.OPENROUTER_URL
        if self.provider == self.PROVIDER_NANOGPT:
            return self.NANOGPT_URL
        return self.base_url.rstrip("/")

    @property
    def hosted(self):
        """OpenRouter or NanoGPT: the app's default models (Bulba's, the translator) are available there."""
        return self.provider in self.HOSTED

    @property
    def key_hint(self):
        return f"…{self.api_key[-4:]}" if len(self.api_key) >= 8 else ("set" if self.api_key else "")


class TaskSetting(models.Model):
    """Which connection/model a task (chat, summary, ...) uses, and when it runs."""
    MODE_AUTO = "auto"
    MODE_MANUAL = "manual"
    MODES = [(MODE_AUTO, "Automatic"), (MODE_MANUAL, "Manual only")]

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="task_settings")
    task = models.CharField(max_length=32)
    # Empty profile = use the main chat connection
    profile = models.ForeignKey(ConnectionProfile, on_delete=models.SET_NULL, null=True, blank=True,
                                related_name="tasks")
    # Empty model = use the profile's model
    model = models.CharField(max_length=256, blank=True)
    enabled = models.BooleanField(default=True)
    mode = models.CharField(max_length=16, choices=MODES, default=MODE_MANUAL)
    interval = models.PositiveIntegerField(default=10, help_text="Run every N messages (automatic mode)")
    # Background jobs only: the most this job sends at once (tokens); empty = the chat's context size
    context = models.PositiveIntegerField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "task"], name="unique_task_per_user")]

    def __str__(self):
        return f"{self.user} / {self.task}"


class UsageRecord(models.Model):
    """The cost of one AI request, as the provider reported it (OpenRouter does), for the spending meter."""
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="usage_records")
    task = models.CharField(max_length=32)
    model = models.CharField(max_length=256, blank=True)
    cost = models.FloatField(default=0)
    time_create = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        indexes = [models.Index(fields=["user", "time_create"])]


class Activity(models.Model):
    """What a signed-in person did and when, for usage numbers (users/usage.py): pages they opened, and actions
    (sending a message, saving a setting), at most one action a minute. No content, only the path."""
    KIND_PAGE, KIND_ACTION = "page", "action"
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="activity")
    at = models.DateTimeField(auto_now_add=True, db_index=True)
    kind = models.CharField(max_length=8)
    path = models.CharField(max_length=200)

    class Meta:
        indexes = [models.Index(fields=["user", "at"])]
