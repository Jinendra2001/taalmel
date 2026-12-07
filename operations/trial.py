from datetime import timedelta
import hashlib
import secrets
from uuid import uuid4

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import signing
from django.db import OperationalError, transaction
from django.db.models import F, Q
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.crypto import salted_hmac
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from . import services
from .demo_fixtures import DEMO_PERSONAS, populate_wedding
from .models import Event, InputJournalEntry, Membership, PublicTrial, TrialStartBucket


TURN_LIMIT = 2
LIFETIME = timedelta(hours=1)
PEER_HOURLY_LIMIT = 24
GLOBAL_DAILY_LIMIT = 120
ROLES = {Membership.Role.WORKER, Membership.Role.OWNER, Membership.Role.CLIENT}
ROLE_SESSION = "taalmel_public_role"
BROWSER_COOKIE = "taalmel_demo"
BROWSER_SALT = "taalmel.public-demo.browser"
READBACK_SALT = "taalmel.public-demo.readback"
READBACK_SLOTS = {"reply": "reply_readback_at", "confirmation": "confirmation_readback_at"}


def _browser_digest(request):
    token = request.get_signed_cookie(BROWSER_COOKIE, default=None, salt=BROWSER_SALT,
                                      max_age=settings.SESSION_COOKIE_AGE)
    return hashlib.sha256(token.encode("ascii")).hexdigest() if token else None


def _live(request):
    digest = _browser_digest(request)
    if digest is None:
        return None
    return PublicTrial.objects.filter(browser_digest=digest, expires_at__gt=timezone.now()).first()


def payload(demo, role):
    return {
        "role": role, "remaining": max(0, TURN_LIMIT - demo.turns_used), "limit": TURN_LIMIT,
        "expires_at": demo.expires_at.isoformat(),
    }


def attach(request):
    """Authenticate a synthetic viewer for this demo request only."""
    if request.user.is_authenticated:
        return False
    role = request.session.get(ROLE_SESSION)
    if role not in ROLES:
        return False
    demo = _live(request)
    if demo is None:
        return False
    member = Membership.objects.filter(event_id=demo.event_id, role=role).select_related("user").first()
    if member is None:
        return False
    request.user = member.user
    request.public_trial = demo
    request.public_trial_role = role
    return True


def spend_turn(request):
    demo = getattr(request, "public_trial", None)
    if demo is None:
        return
    now = timezone.now()
    live = PublicTrial.objects.filter(pk=demo.pk, expires_at__gt=now)
    spent = live.filter(turns_used__lt=TURN_LIMIT).update(turns_used=F("turns_used") + 1)
    turns_used = live.values_list("turns_used", flat=True).first()
    if turns_used is None:
        raise services.DomainError("This demo expired. Choose a role to try again.", 401)
    demo.turns_used = turns_used
    if not spent:
        raise services.DomainError("You've used both demo turns. You can still explore the event.", 429)


def readback_token(request, entry, text, language, slot):
    return signing.dumps(
        {"trial": request.public_trial.pk.hex, "entry": entry.pk, "slot": slot,
         "text": text, "language": language},
        salt=READBACK_SALT, compress=True,
    )


def claim_readback(request, token):
    try:
        claim = signing.loads(token, salt=READBACK_SALT, max_age=LIFETIME.total_seconds())
    except signing.BadSignature:
        raise services.DomainError("This demo reply is unavailable for playback.", 403) from None
    demo = request.public_trial
    slot = claim.get("slot")
    if claim.get("trial") != demo.pk.hex or slot not in READBACK_SLOTS:
        raise services.DomainError("This demo reply is unavailable for playback.", 403)
    field = READBACK_SLOTS[slot]
    entries = InputJournalEntry.objects.filter(pk=claim["entry"], event_id=demo.event_id, actor=request.user)
    if slot == "confirmation":
        entries = entries.filter(status=InputJournalEntry.Status.CONFIRMED)
    if not entries.exists():
        raise services.DomainError("This demo reply is unavailable for playback.", 403)
    if not entries.filter(**{f"{field}__isnull": True}).update(**{field: timezone.now()}):
        raise services.DomainError("This reply has already been processed. Use its audio controls to replay it.", 409)
    return claim["text"], claim["language"]


def _purge_expired(now, browser_digest):
    # Leave a short gap for requests admitted immediately before expiration.
    expired = PublicTrial.objects.filter(expires_at__lte=now).filter(
        Q(expires_at__lte=now - timedelta(minutes=2)) | Q(browser_digest=browser_digest),
    )
    event_ids = list(expired.values_list("event_id", flat=True))
    if not event_ids:
        return
    account_ids = list(Membership.objects.filter(event_id__in=event_ids).values_list("user_id", flat=True))
    Event.objects.filter(pk__in=event_ids).delete()
    get_user_model().objects.filter(pk__in=account_ids, username__startswith="trial-", is_active=False).delete()


def _charge_start(bucket, limit):
    if not TrialStartBucket.objects.filter(pk=bucket.pk, starts__lt=limit).update(starts=F("starts") + 1):
        raise services.DomainError("The public demo is busy. Please try again later.", 429)


@transaction.atomic
def _allocate(browser_digest, peer):
    now = timezone.now()
    day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    hour = now.replace(minute=0, second=0, microsecond=0)
    quota, _ = TrialStartBucket.objects.get_or_create(scope="global", window=day)
    # Serialize fresh starts, including concurrent starts for the same browser.
    TrialStartBucket.objects.filter(pk=quota.pk).update(starts=F("starts"))
    existing = PublicTrial.objects.filter(browser_digest=browser_digest, expires_at__gt=now).first()
    if existing:
        return existing
    _charge_start(quota, GLOBAL_DAILY_LIMIT)
    peer_scope = salted_hmac("taalmel.public-demo.peer", peer, algorithm="sha256").hexdigest()
    peer_bucket, _ = TrialStartBucket.objects.get_or_create(scope=peer_scope, window=hour)
    _charge_start(peer_bucket, PEER_HOURLY_LIMIT)

    _purge_expired(now, browser_digest)
    TrialStartBucket.objects.filter(window__lt=day).delete()
    event = Event.objects.create(name="Mehta Sangeet", venue="The Courtyard, Jaipur",
                                 event_date=timezone.localdate(), clock=1063, budget_total=120000)
    trial_id = uuid4()
    accounts = {}
    User = get_user_model()
    for role, first_name, last_name in DEMO_PERSONAS:
        actor = User(username=f"trial-{trial_id.hex}-{role}", first_name=first_name, last_name=last_name, is_active=False)
        actor.set_unusable_password()
        accounts[role] = actor
    User.objects.bulk_create(accounts.values())
    populate_wedding(event, accounts)
    return PublicTrial.objects.create(id=trial_id, event=event, browser_digest=browser_digest,
                                      expires_at=now + LIFETIME)


def _render_picker(request, message="", status=200):
    demo = _live(request)
    role = request.session.get(ROLE_SESSION)
    response = render(request, "operations/trial_roles.html", {
        "trial": payload(demo, role) if demo else None,
        "trial_error": message,
    }, status=status)
    if _browser_digest(request) is None:
        response.set_signed_cookie(
            BROWSER_COOKIE, secrets.token_urlsafe(32), salt=BROWSER_SALT, max_age=settings.SESSION_COOKIE_AGE,
            httponly=True, secure=settings.SESSION_COOKIE_SECURE, samesite="Lax",
        )
    return response


@require_GET
@never_cache
def picker(request):
    if request.user.is_authenticated:
        return redirect("workspace")
    return _render_picker(request)


@require_POST
@never_cache
def start(request):
    if request.user.is_authenticated:
        return redirect("workspace")
    role = request.POST.get("role")
    if role not in ROLES:
        return _render_picker(request, "Choose Worker, Boss or Client.", 400)
    browser_digest = _browser_digest(request)
    if browser_digest is None:
        return redirect("demo")
    try:
        if _live(request) is None:
            # Read the connection peer. Forwarded IP headers are not trusted here.
            _allocate(browser_digest, request.META.get("REMOTE_ADDR", "unknown"))
    except services.DomainError as exc:
        return _render_picker(request, str(exc), exc.status)
    except OperationalError as exc:
        if "locked" not in str(exc).lower():
            raise
        return _render_picker(request, "The demo is busy for a moment. Choose a role again.", 409)
    request.session[ROLE_SESSION] = role
    url = reverse("demo_workspace")
    if role != Membership.Role.WORKER:
        url += "?view=analytics&ask=1"
    return redirect(url)


@require_GET
@never_cache
def workspace(request):
    if request.user.is_authenticated:
        return redirect("workspace")
    if not attach(request):
        return redirect("demo")
    return render(request, "operations/app.html", {"trial": payload(request.public_trial, request.public_trial_role)})
