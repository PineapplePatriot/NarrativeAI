import json
import logging
import os

from django.db import transaction
from django.http import JsonResponse
from django.utils.http import url_has_allowed_host_and_scheme

# --- Django auth ---
from django.contrib.auth import authenticate, login, logout, get_user_model
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.views import LoginView, PasswordChangeView

# --- Django core ---
from django.http import HttpResponse, HttpResponseRedirect
from django.shortcuts import render, redirect
from django.urls import reverse, reverse_lazy
from django.utils.decorators import method_decorator
from django.views import View
from django.views.generic import CreateView, UpdateView

# --- Local imports ---
from narrative import settings
from .forms import (
    LoginUserForm, RegisterUserForm,
    ProfileUserForm, UserPasswordChangeForm,
)
from .models import ApiConfig, ConnectionProfile, TaskSetting


class LoginUser(LoginView):
    form_class = LoginUserForm
    template_name = 'users/login.html'
    extra_context = {"title": "Log in"}


def forgot_password(request):
    """Their email -> a link to set a new password (users/password_reset.py)."""
    from users import password_reset, verification
    sent, error, email = False, "", ""
    if request.method == "POST":
        email = str(request.POST.get("email") or "").strip()[:254]
        if not verification.enabled():
            error = "Password reset by email isn't set up on this server. Ask the people running this test."
        elif "@" not in email:
            error = "Type the email you signed up with."
        else:
            error = password_reset.request_reset(request, email) or ""
            sent = not error
    return render(request, "users/forgot.html", {"sent": sent, "error": error, "email": email,
                                                 "hours": password_reset.LINK_HOURS})


def reset_password(request, uidb64, token):
    """The link from the email: set a new password, then log in with it."""
    from django.contrib.auth.forms import SetPasswordForm
    from users import password_reset
    user = password_reset.user_for(uidb64, token)
    if user is None:
        return render(request, "users/reset.html", {"bad_link": True})
    form = SetPasswordForm(user, request.POST or None)
    for f in form.fields.values():
        f.widget.attrs["class"] = "form-input"
    if request.method == "POST" and form.is_valid():
        form.save()
        if hasattr(user, "email_verified") and not user.email_verified:  # the link proves the email is theirs
            user.email_verified = True
            user.save(update_fields=["email_verified"])
        password_reset.unlock(user)
        return render(request, "users/reset.html", {"done": True, "username": user.username})
    return render(request, "users/reset.html", {"form": form, "username": user.username})


class RegisterUser(CreateView):
    form_class = RegisterUserForm
    template_name = 'users/register.html'
    extra_context = {"title": "Create an account"}
    success_url = reverse_lazy('users:welcome')  # після успішної реєстрації

    def form_valid(self, form):
        # Signed in straight away, then the welcome page (key + model), no second password prompt
        from django.contrib.auth import login
        from users import verification
        response = super().form_valid(form)
        login(self.request, self.object, backend="django.contrib.auth.backends.ModelBackend")
        if verification.enabled():  # the link goes out now; until it's clicked, only the waiting page opens
            self.object.email_verified = False
            self.object.save(update_fields=["email_verified"])
            self.request.session["verify_error"] = verification.send(self.request, self.object) or ""
            response = redirect("users:verify")
        # Everyone starts with the shipped characters (Il Dottore, his lore, pictures and music), as the demo does
        from mainapp.management.commands.seed_demo import load_packs
        try:
            load_packs(self.object)
        except Exception:  # never block a sign-up over it
            logging.getLogger(__name__).exception("Couldn't add the starting characters for %s", self.object)
        return response


class ProfileUser(LoginRequiredMixin, UpdateView):
    model = get_user_model()
    form_class = ProfileUserForm
    template_name = 'users/profile.html'
    extra_context = {
        'title': 'Profile',
        'default_image': settings.DEFAULT_USER_IMAGE,             }

    def get_success_url(self):
        return reverse_lazy('home')

    def get_object(self, queryset=None):
        return self.request.user

    def get_context_data(self, **kwargs):
        from mainapp import translation
        context = super().get_context_data(**kwargs)
        context["language_rule"] = translation.language_rule_in_preset(self.request.user)
        user = self.request.user
        context["persona_pictures"] = [(m, getattr(user, f"persona_photo_{m}").url if getattr(user, f"persona_photo_{m}") else "")
                                       for m in ("neutral", "happy", "sad", "angry", "surprised", "scared", "confused",
                                                 "calm", "scheming")]
        from mainapp import card_sections
        context["persona_parts"] = [{"key": k, "title": t, "hint": card_sections.PERSONA_HINTS[k]} for k, t in card_sections.PERSONA]
        return context

    def form_valid(self, form):
        from mainapp import translation
        response = super().form_valid(form)
        # Read in another language: the old "Write the whole story in X." would fight the English the AI now writes
        if translation.reading_language(self.object) and self.request.POST.get("drop_language_rule"):
            translation.drop_language_rule(self.object)
        return response

class UserPasswordChange(LoginRequiredMixin, PasswordChangeView):
    form_class = UserPasswordChangeForm
    success_url = reverse_lazy("users:password_change_done")
    template_name = "users/password_change_form.html"


def _connections_state(user):
    from mainapp.ai_client import TASKS, get_task_setting

    profiles = [{
        "id": p.id, "name": p.name, "provider": p.provider, "base_url": p.base_url,
        "model": p.model, "key_hint": p.key_hint, "has_key": bool(p.api_key),
    } for p in ConnectionProfile.objects.filter(user=user)]

    tasks = []
    for task, info in TASKS.items():
        if info.get("hidden"):
            continue
        ts = get_task_setting(user, task)
        tasks.append({
            "task": task, "label": info["label"], "help": info["help"],
            "schedulable": info.get("schedulable", False), "toggleable": info.get("toggleable", False),
            "profile_id": ts.profile_id, "model": ts.model, "enabled": ts.enabled,
            "mode": ts.mode, "interval": ts.interval, "context": ts.context,
        })
    api_config = ApiConfig.objects.filter(user=user).first()
    eleven = api_config.eleven_key if api_config else ""
    return {
        "profiles": profiles,
        "tasks": tasks,
        "providers": [{"value": v, "label": l} for v, l in ConnectionProfile.PROVIDERS],
        "eleven_key_hint": f"…{eleven[-4:]}" if len(eleven) >= 8 else ("set" if eleven else ""),
    }


class ConnectionsError(Exception):
    pass


@transaction.atomic
def _save_connections(user, data):
    from mainapp.ai_client import TASKS, get_task_setting

    valid_providers = {v for v, _ in ConnectionProfile.PROVIDERS}
    existing = {p.id: p for p in ConnectionProfile.objects.filter(user=user)}
    ref_to_profile = {}  # client id (int or "new-1") -> saved profile
    seen_names = set()

    incoming = data.get("profiles", [])
    keep_ids = {p.get("id") for p in incoming if isinstance(p.get("id"), int)}
    for pid, profile in existing.items():
        if pid not in keep_ids:
            profile.delete()

    for item in incoming:
        name = (item.get("name") or "").strip()
        if not name:
            raise ConnectionsError("Every connection needs a name.")
        if name.lower() in seen_names:
            raise ConnectionsError(f'Two connections are called "{name}".')
        seen_names.add(name.lower())

        provider = item.get("provider")
        if provider not in valid_providers:
            raise ConnectionsError(f'"{name}": unknown provider.')
        model = (item.get("model") or "").strip()
        if not model:
            raise ConnectionsError(f'"{name}": choose a model.')
        base_url = (item.get("base_url") or "").strip()
        if provider == ConnectionProfile.PROVIDER_CUSTOM and not base_url.startswith(("http://", "https://")):
            raise ConnectionsError(f'"{name}": enter the API base URL, starting with http:// or https://.')

        profile = existing.get(item.get("id")) if isinstance(item.get("id"), int) else None
        if profile is None:
            profile = ConnectionProfile(user=user)
        new_key = (item.get("api_key") or "").strip()
        if new_key:
            profile.api_key = new_key  # blank means "keep the saved key"
        if provider in ConnectionProfile.HOSTED and not profile.api_key:
            raise ConnectionsError(f'"{name}": enter your {dict(ConnectionProfile.PROVIDERS)[provider]} API key.')

        profile.name, profile.provider, profile.base_url, profile.model = name, provider, base_url, model
        profile.save()
        ref_to_profile[item.get("id")] = profile

    for item in data.get("tasks", []):
        task = item.get("task")
        if task not in TASKS or TASKS[task].get("hidden"):
            continue
        ts = get_task_setting(user, task)
        ts.profile = ref_to_profile.get(item.get("profile_id"))
        ts.model = (item.get("model") or "").strip()
        if not TASKS[task].get("model_only"):  # (Watch is switched on and off on the Extras page, not here)
            ts.enabled = bool(item.get("enabled", True)) if TASKS[task].get("toggleable") else True
        if TASKS[task].get("schedulable"):
            ts.mode = item.get("mode") if item.get("mode") in dict(TaskSetting.MODES) else TaskSetting.MODE_MANUAL
            try:
                ts.interval = max(1, int(item.get("interval") or 10))
            except (TypeError, ValueError):
                ts.interval = 10
            try:  # empty = the chat's context size; never below a working minimum
                ts.context = max(4096, min(2_000_000, int(item["context"]))) if item.get("context") else None
            except (TypeError, ValueError):
                ts.context = None
        ts.save()

    # The main chat always has a connection once any exists
    chat = TaskSetting.objects.filter(user=user, task="chat").first()
    first = ConnectionProfile.objects.filter(user=user).first()
    if first and (chat is None or chat.profile is None):
        chat = chat or TaskSetting(user=user, task="chat")
        chat.profile = first
        chat.save()

    api_config, _ = ApiConfig.objects.get_or_create(user=user)
    if data.get("clear_eleven_key"):
        api_config.eleven_key = ""
    elif (data.get("eleven_key") or "").strip():
        api_config.eleven_key = data["eleven_key"].strip()
    api_config.save()


@login_required
def connections(request):
    if request.method == "POST":
        try:
            data = json.loads(request.body.decode("utf-8"))
            _save_connections(request.user, data)
        except (ValueError, UnicodeDecodeError):
            return JsonResponse({"error": "Invalid request."}, status=400)
        except ConnectionsError as e:
            return JsonResponse({"error": str(e)}, status=400)
        return JsonResponse({"status": "ok", "state": _connections_state(request.user)})

    next_url = request.GET.get("next", "")
    if not url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}):
        next_url = ""
    return render(request, "users/api_config.html", {
        "state": _connections_state(request.user),
        "next_url": next_url,
    })


@login_required
def connections_test(request):
    from mainapp.ai_client import test_connection

    if request.method != "POST":
        return JsonResponse({"error": "POST only"}, status=405)
    try:
        data = json.loads(request.body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return JsonResponse({"error": "Invalid request."}, status=400)

    api_key = (data.get("api_key") or "").strip()
    if not api_key and isinstance(data.get("id"), int):
        saved = ConnectionProfile.objects.filter(user=request.user, id=data["id"]).first()
        api_key = saved.api_key if saved else ""
    ok, message = test_connection(data.get("provider"), data.get("base_url"), api_key, data.get("model"))
    return JsonResponse({"ok": ok, "message": message})


class MyLogoutView(View):
    def get(self, request):
        logout(request)
        return redirect(reverse_lazy('users:login'))


# --- First run: an OpenRouter key and the model you want to chat with ---------------------

def _welcome_models():
    from mainapp import model_profiles
    cards = []
    for p in model_profiles.all_profiles():
        card = p.get("card") or {}
        cards.append({"id": p["id"], "name": p["name"], "openrouter": p["ids"].get("openrouter", ""),
                      "recommended": bool(card.get("recommended")), "price": card.get("price", ""),
                      "best_for": card.get("best_for", ""), "watch_out": card.get("watch_out", ""),
                      "order": card.get("order", 99)})
    return sorted(cards, key=_welcome_order)


def _welcome_order(card):
    """The popular ones first, in their own order (cheapest to priciest); then the rest from cheapest to priciest:
    by OpenRouter's live prices when they can be read (a typical message: 8k in, 800 out), else by price tier."""
    if card["recommended"]:
        return (0, card["order"], 0, 0)
    from mainapp import pricing
    rate = pricing.per_token(card["openrouter"])
    return (1, len(card["price"]) if not rate else 0, rate[0] * 8000 + rate[1] * 800 if rate else 0, card["order"])


@login_required
def welcome(request):
    """Two questions instead of the full Connections page: your key, and your chat model."""
    from mainapp import ai_client
    from mainapp.ai_client import get_task_setting, main_profile, test_connection

    models = _welcome_models()
    current = main_profile(request.user)
    if request.method == "POST":
        try:
            data = json.loads(request.body.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return JsonResponse({"error": "Invalid request."}, status=400)
        if data.get("action") == "ready":  # the ready preset only, no Penafora
            from mainapp import starters
            try:
                obj = starters.apply_ready(request.user, data.get("starter"), mode=data.get("control"), extensions=data.get("extensions") or [])
            except ValueError as e:
                return JsonResponse({"error": str(e)}, status=400)
            return JsonResponse({"status": "ok", "preset": obj.name, "next": reverse("characters_list")})
        choice = next((m for m in models if m["id"] == data.get("model")), None)
        if choice is None or not choice["openrouter"]:
            return JsonResponse({"error": "Pick one of the models."}, status=400)
        provider = data.get("provider") if data.get("provider") in ConnectionProfile.HOSTED else ConnectionProfile.PROVIDER_OPENROUTER
        label = dict(ConnectionProfile.PROVIDERS)[provider]
        api_key = (data.get("api_key") or "").strip()
        if not api_key and current and current.provider == provider:
            api_key = current.api_key  # keep the saved key
        if not api_key:
            return JsonResponse({"error": f"Paste your {label} key first."}, status=400)
        if not data.get("skip_check"):
            ok, message = test_connection(provider, "", api_key, choice["openrouter"])
            if not ok:
                return JsonResponse({"error": message, "can_skip": True}, status=400)

        profile = current if current and current.provider == provider else None
        if profile is None:
            profile = ConnectionProfile.objects.filter(user=request.user, provider=provider).first()
        if profile is None:
            name = "Main"
            while ConnectionProfile.objects.filter(user=request.user, name=name).exists():
                name = f"{name} ({label})"
            profile = ConnectionProfile(user=request.user, name=name, provider=provider)
        # The app's model names (OpenRouter's); requests to NanoGPT are matched to its spelling (mainapp/nanogpt.py)
        profile.api_key, profile.model = api_key, choice["openrouter"]
        profile.save()
        chat = get_task_setting(request.user, "chat")
        chat.profile, chat.model = profile, ""
        chat.save()
        from mainapp import starters
        return JsonResponse({"status": "ok", "model": choice["name"], "ready": starters.ready_for(choice["id"])})

    return render(request, "users/welcome.html", {"welcome_data": {
        "models": models,
        "has_key": bool(current and current.hosted and current.api_key),
        "provider": current.provider if current and current.hosted else "openrouter",
        "current_model": current.model if current else "",
        "connected": ai_client.has_connection(request.user),
    }})


# --- Extras: the feature switches in plain words (for people who skip Penafora) --------------

BACKGROUND_TASKS = ("summary", "memory", "trackers", "emotion", "voice_split")


def _cheap_models():
    return [m for m in _welcome_models() if m["price"] == "$"]


def _extras_state(user):
    from mainapp.ai_client import get_task_setting, main_profile
    from mainapp.game import user_default as game_default
    from mainapp.extras import ideas_on, kinds_for as story_extras
    main = main_profile(user)
    settings_ = {t: get_task_setting(user, t) for t in ("summary", "trackers", "emotion")}
    bg_profiles = {get_task_setting(user, t).profile_id for t in BACKGROUND_TASKS}
    bg = ConnectionProfile.objects.filter(id=next(iter(bg_profiles))).first() if len(bg_profiles) == 1 else None
    cheap = next((m for m in _cheap_models() if bg and main and bg.id != main.id and bg.model == m["openrouter"]), None)
    eleven = ApiConfig.objects.filter(user=user).first()
    return {
        "chat_model": next((m["name"] for m in _welcome_models() if main and m["openrouter"] == main.model), main.model if main else ""),
        "has_eleven_key": bool(eleven and eleven.eleven_key),
        "summary": {"mode": settings_["summary"].mode, "interval": settings_["summary"].interval},
        "trackers": {"mode": settings_["trackers"].mode, "interval": settings_["trackers"].interval},
        "memory": {"mode": get_task_setting(user, "memory").mode, "interval": get_task_setting(user, "memory").interval,
                   "on": get_task_setting(user, "memory").enabled},
        "sprites": settings_["emotion"].enabled,
        "game": game_default(user),
        "story_extras": story_extras(user),
        "custom_object": _custom_object(user),  # ✨ "My own object" (a preset module the AI designs)
        "ideas": ideas_on(user),
        "watch": get_task_setting(user, "watch").enabled,
        "watch_memory": _watch_memory(user),
        "fix_model": _watch_memory(user)["fix_model"],  # who rewrites habits they approved (bulba/polish.py)
        "background": cheap["id"] if cheap else "chat",
        "jobs_context": get_task_setting(user, "summary").context or 0,  # 0: they follow the chat's context
        "chat_context_restore": _chat_context_now(user),  # for Undo of Penafora's form
        "thinking": _thinking_now(user),
        "background_thinking": _background_thinking(user),
        "cheap_models": [m for m in _cheap_models() if not (main and m["openrouter"] == main.model)],
        "openrouter": bool(main and main.hosted),
    }


def _custom_object(user):
    """{"on", "text"}: the active preset's "My own object" module."""
    from mainapp import experiences, presets
    try:
        item = next((m for m in experiences.module_states(presets.normalize(presets.get_active(user).data))
                     if m["key"] == experiences.CUSTOM_OBJECT), None)
    except Exception:
        item = None
    return {"on": bool(item and item["on"]), "text": (item or {}).get("custom") or ""}


def _thinking_now(user):
    from mainapp import samplers
    return samplers.thinking_now(user)


def _background_thinking(user):
    from mainapp import samplers
    return samplers.background_thinking(user)


def _chat_context_now(user):
    """What the chat's context size is now: the chosen value and the active preset's setting."""
    from mainapp import presets, samplers
    from mainapp.ai_client import get_task_setting
    return {"chosen": get_task_setting(user, "chat").context,
            "size": samplers.normalize(presets.get_active(user).data.get("samplers")).get("context_size")}


def set_chat_context(user, value=None, restore=None):
    """The chat's context size (Penafora's memory slider): remembered for presets made later, and set on the
    active one now. `restore` puts back what _chat_context_now returned."""
    from mainapp import presets, samplers
    from mainapp.ai_client import get_task_setting
    chat = get_task_setting(user, "chat")
    chat.context = restore["chosen"] if restore else value
    chat.save()
    preset = presets.get_active(user)
    current = samplers.normalize(preset.data.get("samplers"))
    current["context_size"] = (restore or {}).get("size") or {"on": True, "value": value}
    preset.data = {**preset.data, "samplers": current}
    preset.save(update_fields=["data", "time_update"])


def _watch_memory(user):
    from mainapp.bulba import watch
    return watch.memory(user)


def apply_extras(user, data):
    """Saves the Extras switches (also used by Penafora's proposals). Returns an error message or None."""
    from mainapp.ai_client import get_task_setting, main_profile
    # Check everything first, so a mistake changes nothing
    background = data.get("background")
    main = main_profile(user)
    choice = None
    if background and background != "chat":
        choice = next((m for m in _cheap_models() if m["id"] == background), None)
        if choice is None:
            return "Pick one of the listed models."
        if not (main and main.hosted and main.api_key):
            return "A cheaper model needs your OpenRouter key; set it on the welcome page first."

    with transaction.atomic():
        for task in ("summary", "trackers", "memory"):
            item = data.get(task) if isinstance(data.get(task), dict) else {}
            if task == "memory" and not item:
                continue
            setting = get_task_setting(user, task)
            if item.get("mode") in (TaskSetting.MODE_AUTO, TaskSetting.MODE_MANUAL):
                setting.mode = item["mode"]
            if isinstance(item.get("on"), bool):  # story memory: on for new chats, or off (manual summary)
                setting.enabled = item["on"]
            try:
                setting.interval = max(1, min(200, int(item.get("interval", setting.interval))))
            except (TypeError, ValueError):
                pass
            setting.save()
        if isinstance(data.get("story_extras"), list):
            from mainapp import extras
            extras.set_kinds(user, data["story_extras"])
        if isinstance(data.get("custom_object"), dict):  # ✨ "My own object", in the active preset
            from mainapp import experiences, presets
            active = presets.get_active(user)
            text = str(data["custom_object"].get("text") or "").strip()[:1500]
            on = bool(data["custom_object"].get("on")) and bool(text)
            active.data = experiences.set_modules(presets.normalize(active.data), {experiences.CUSTOM_OBJECT: on},
                                                  custom=text)
            active.save(update_fields=["data"])
        if isinstance(data.get("ideas"), bool):
            from mainapp import extras
            extras.set_ideas(user, data["ideas"])
        if isinstance(data.get("watch"), bool):
            from mainapp.bulba import watch as watch_switch
            watch_switch.set_on(user, data["watch"])  # back on: the first-time note shows again
        if data.get("fix_model") in ("bulba", "chat"):
            from mainapp.bulba import watch as watch_mod
            watch_mod.change_memory(user, "fix_model", new=data["fix_model"])
        if data.get("game") in ("off", "dice", "full"):
            from mainapp import game
            game.set_user_default(user, data["game"])
        if data.get("jobs_context") is not None:  # how much summaries, story memory and trackers read at most
            try:
                limit = int(data["jobs_context"])
            except (TypeError, ValueError):
                limit = None
            if limit is not None:  # 0: back to following the chat's context
                limit = max(4096, min(2_000_000, limit)) if limit > 0 else None
                for task in ("summary", "memory", "trackers"):
                    setting = get_task_setting(user, task)
                    setting.context = limit
                    setting.save()
        if data.get("chat_context"):
            set_chat_context(user, max(4096, min(2_000_000, int(data["chat_context"]))))
        elif isinstance(data.get("chat_context_restore"), dict):
            set_chat_context(user, restore=data["chat_context_restore"])
        if data.get("background_thinking") in ("light", "model"):
            from mainapp import samplers
            samplers.set_background_thinking(user, data["background_thinking"])
        if data.get("thinking") in ("default", "off", "light", "full"):
            from mainapp import samplers
            from mainapp.ai_client import resolve
            try:
                samplers.set_thinking(user, data["thinking"], resolve(user, "chat")[1])
            except ValueError:
                pass  # a level this chat model can't do: left as it is
        if "sprites" in data:
            emotion = get_task_setting(user, "emotion")
            emotion.enabled = bool(data["sprites"])
            emotion.save()

        eleven = ApiConfig.objects.get_or_create(user=user)[0]
        if data.get("remove_eleven_key"):
            eleven.eleven_key = ""
        elif (data.get("eleven_key") or "").strip():
            eleven.eleven_key = data["eleven_key"].strip()
        eleven.save()

        if background == "chat":
            for task in BACKGROUND_TASKS:
                setting = get_task_setting(user, task)
                setting.profile, setting.model = None, ""
                setting.save()
        elif choice:
            bg, _ = ConnectionProfile.objects.get_or_create(
                user=user, name="Background (cheaper)",
                defaults={"provider": main.provider})
            bg.provider, bg.api_key, bg.model = main.provider, main.api_key, choice["openrouter"]
            bg.save()
            for task in BACKGROUND_TASKS:
                setting = get_task_setting(user, task)
                setting.profile, setting.model = bg, ""
                setting.save()
    return None


def _watch_memory_post(user, data, state):
    """What Penafora Watch looks for and learned: reword, forget, switch habits off and on, add their own.
    `state(user)` is the page's state, sent back after a change."""
    from mainapp.bulba import watch
    try:
        if data.get("op") == "word_dislike":  # Penafora words what they dislike; they check it before adding
            return JsonResponse({"status": "ok", "suggestion": watch.word_dislike(user, data.get("new"))})
        if data.get("op") == "add_dislike":
            watch.add_dislike(user, data.get("name"), data.get("about"))
        else:
            watch.change_memory(user, data.get("op"), str(data.get("old") or ""), data.get("new"))
    except ValueError as e:
        return JsonResponse({"error": str(e)}, status=400)
    return JsonResponse({"status": "ok", "state": state(user)})


@login_required
def delete_account(request):
    """The person deletes their own account and everything in it, after typing their password."""
    from django.contrib.auth import logout
    from . import account
    error = ""
    if request.method == "POST":
        if not request.user.check_password(request.POST.get("password") or ""):
            error = "Wrong password."
        elif request.POST.get("confirm") != "on":
            error = "Tick the box to confirm."
        else:
            user = request.user
            logout(request)
            account.delete_account(user)
            return render(request, "users/deleted.html")
    return render(request, "users/delete_account.html", {"error": error})


@login_required
def notebook(request):
    """Penafora's notebook: what Watch looks for (and the user can switch off or add), what it learned about
    their taste, and what the whole account has spent."""
    from mainapp.bulba import watch
    if request.method == "POST":
        try:
            data = json.loads(request.body.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return JsonResponse({"error": "Invalid request."}, status=400)
        return _watch_memory_post(request.user, data, watch.notebook)
    return render(request, "users/notebook.html", {"notebook_data": watch.notebook(request.user),
                                                   "joined": request.user.date_joined})


@login_required
def extras(request):
    from mainapp.ai_client import get_task_setting, main_profile

    if request.method == "POST":
        try:
            data = json.loads(request.body.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return JsonResponse({"error": "Invalid request."}, status=400)
        if data.get("action") == "watch_memory":
            return _watch_memory_post(request.user, data, _extras_page_state)
        error = apply_extras(request.user, data)
        if error:
            return JsonResponse({"error": error}, status=400)
        return JsonResponse({"status": "ok", "state": _extras_page_state(request.user)})

    from mainapp import html_objects, presets
    taken = html_objects.replaced_kinds(presets.normalize(presets.get_active(request.user).data))
    from django.urls import reverse
    from mainapp import trackers as tracker_mod
    from mainapp.models import Character
    icons = {t["id"]: t for t in tracker_mod.TRACKERS}
    cards = []
    for c in Character.objects.filter(author=request.user).order_by("name"):
        config = tracker_mod.normalize_config(c.tracker_config)
        on = [{"icon": icons[t]["icon"], "label": icons[t]["label"]} for t, v in config["trackers"].items()
              if v.get("on") and t in icons]
        cards.append({"name": c.name, "url": reverse("tracker_setup", args=[c.slug]), "on": on,
                      "photo": c.photo_neutral.url if c.photo_neutral else ""})
    return render(request, "users/extras.html", {"extras_data": _extras_page_state(request.user), "designed_by_ai": taken,
                                                 "tracker_characters": cards})


def _extras_page_state(user):
    """The Extras page: its switches, plus the chat memory slider and the prices its estimates use."""
    from mainapp.bulba.agent import memory_and_prices
    from mainapp.ai_client import get_task_setting
    state = _extras_state(user)
    out = {**state, **memory_and_prices(user, state)}
    # The page's slider is the background jobs' reading limit (summary, story memory, trackers): theirs if set,
    # else they follow the chat's context
    own = get_task_setting(user, "summary").context
    out["jobs_window"] = {"value": own or out["window"]["value"], "max": out["window"]["max"], "own": bool(own)}
    return out


@login_required
def feedback_done(request):
    """They filled in the feedback form: the button and the reminder go away for good."""
    if request.method != "POST":
        return JsonResponse({"error": "POST only"}, status=405)
    request.user.feedback_done = True
    request.user.save(update_fields=["feedback_done"])
    return JsonResponse({"status": "ok"})


def can_see_stats(user):
    """Staff, or a username listed in the STATS_USERS variable on the server (comma-separated)."""
    allowed = {u.strip().lower() for u in os.environ.get("STATS_USERS", "").split(",") if u.strip()}
    return user.is_authenticated and (user.is_staff or user.username.lower() in allowed)


@login_required
def stats(request):
    """The usage numbers (users/usage.py), for the project's owners only."""
    from django.http import Http404, HttpResponse
    from users import usage
    if not can_see_stats(request.user):
        raise Http404()
    from mainapp import messenger
    messenger.use_browser_time_zone(request)  # 🌍 days and weeks in the viewer's time zone, not the server's UTC
    try:
        days = int(request.GET.get("days") or 0) or None
    except ValueError:
        days = None
    if request.GET.get("format") == "backup":
        from django.http import FileResponse
        from users import backup
        handle, name = backup.make_zip()
        return FileResponse(handle, as_attachment=True, filename=name, content_type="application/zip")
    week_starts = "monday" if request.GET.get("week") == "monday" else "sunday"  # 📅 Sunday weeks unless asked
    data = usage.report(days=days, exclude=() if request.GET.get("demo") else ("demo",), week_starts=week_starts)
    if request.GET.get("format") == "csv":
        response = HttpResponse(usage.csv_text(data), content_type="text/csv")
        response["Content-Disposition"] = 'attachment; filename="narrativeai-usage.csv"'
        return response
    from django.core.files.storage import default_storage
    from mainapp import media_library
    lib = media_library.uploads()
    return render(request, "users/stats.html", {
        "data": data, "days": days or "", "demo": bool(request.GET.get("demo")),
        "summary": [(usage.label(k), v) for k, v in data["summary"].items()],
        "columns": [usage.COLUMN_LABELS[c] for c in usage.COLUMNS],
        # 🎵🖼️ what they uploaded for everyone (chat backgrounds, music, radio)
        "library": {k: [{**i, "url": default_storage.url(i["file"])} for i in v] for k, v in lib.items()},
        "radio_sets": [g["set"] for g in media_library.catalog().get("radio", [])] + sorted({i["set"] for i in lib["radio"]}),
        "library_note": request.GET.get("library", "")})


@login_required
def stats_library(request):
    """🎵🖼️ Upload a chat background, a track or a radio track for everyone (or take one out): the stats page's
    owners only. Kept on the volume, so they survive deploys."""
    from django.http import Http404
    from django.shortcuts import redirect
    from urllib.parse import quote
    from mainapp import media_library
    if not can_see_stats(request.user) or request.method != "POST":
        raise Http404()
    try:
        if request.POST.get("remove"):
            media_library.remove(request.POST["remove"])
            note = "Removed."
        else:
            upload = request.FILES.get("file")
            if not upload:
                raise ValueError("Choose a file first.")
            kind = request.POST.get("kind")
            media_library.add("music" if kind == "radio" else kind, request.POST.get("name"), upload,
                              radio_set=(request.POST.get("set") or request.POST.get("new_set") or "Uploads") if kind == "radio" else "")
            note = "Added. It's in the pickers now."
    except ValueError as e:
        note = str(e)
    from django.urls import reverse
    return redirect(f"{reverse('users:stats')}?library={quote(note)}#library")


@login_required
def verify(request):
    """"Check your email": where an unconfirmed account waits; it can send the link again."""
    from users import verification
    if request.user.email_verified or not verification.enabled():
        return redirect("users:welcome")
    error = request.session.pop("verify_error", "")
    sent_again = False
    if request.method == "POST":
        error = verification.send(request, request.user) or ""
        sent_again = not error
    return render(request, "users/verify.html", {"error": error, "sent_again": sent_again,
                                                 "days": verification.LINK_DAYS})


def verify_link(request, token):
    """The emailed link: confirms the account (and signs it in, on whatever device they opened it)."""
    from django.contrib.auth import login
    from users import verification
    user = verification.check(token)
    if user is None:
        return render(request, "users/verify.html", {"bad_link": True, "days": verification.LINK_DAYS}, status=400)
    if not user.email_verified:
        user.email_verified = True
        user.save(update_fields=["email_verified"])
    if not request.user.is_authenticated or request.user.pk != user.pk:
        login(request, user, backend="django.contrib.auth.backends.ModelBackend")
    return redirect("users:welcome")
