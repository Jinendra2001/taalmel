import os

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from operations.demo_fixtures import DEMO_PERSONAS, populate_wedding
from operations.models import Event, Membership, Task


SANGEET = "Mehta Sangeet"
SANGEET_VENUE = "The Courtyard, Jaipur"
EXPO = "Bharat Design Expo"


class Command(BaseCommand):
    help = "Create a synthetic sangeet, an expo and scoped Taalmel demo accounts."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help="Reset the two synthetic events to their starting state.")

    @transaction.atomic
    def handle(self, *args, **options):
        private_events = Event.objects.filter(public_trial__isnull=True)
        if options["reset"]:
            private_events.filter(name__in=[SANGEET, EXPO]).delete()
        password = os.environ.get("TAALMEL_DEMO_PASSWORD", "taalmel-demo")
        accounts = {}
        for username, first_name, last_name in DEMO_PERSONAS:
            user, created = get_user_model().objects.get_or_create(username=username, defaults={"first_name": first_name, "last_name": last_name})
            if created or options["reset"]:
                user.set_password(password)
                user.save(update_fields=["password"])
            accounts[username] = user

        wedding, created = private_events.get_or_create(name=SANGEET, defaults={
            "venue": SANGEET_VENUE, "event_date": timezone.localdate(), "clock": 1063, "budget_total": 120000,
        })
        if created:
            populate_wedding(wedding, accounts)
        elif wedding.venue == SANGEET_VENUE and wedding.memberships.filter(
            user=accounts["worker"], role=Membership.Role.WORKER, team="Transport",
        ).exists():
            # Older synthetic fixtures predate the driver check-in feature.
            wedding.tasks.filter(code="TR-01", title="Transport handover", team="Transport",
                                 assignee=accounts["worker"], allow_client_checkin=False).update(allow_client_checkin=True)

        expo, created = private_events.get_or_create(name=EXPO, defaults={
            "venue": "Hall 2, Jaipur", "event_date": timezone.localdate(), "clock": 1063, "budget_total": 80000,
        })
        if created:
            Membership.objects.bulk_create([
                Membership(event=expo, user=accounts["manager"], role="manager", team="Production"),
                Membership(event=expo, user=accounts["owner"], role="owner"),
            ])
            booths = Task.objects.create(event=expo, code="EX-01", title="Booths ready", team="Production",
                                         release=1050, planned_finish=1080, duration=30, state=Task.State.DONE,
                                         actual_start=1050, actual_finish=1060, assignee=accounts["manager"])
            opening = Task.objects.create(event=expo, code="EX-02", title="Exhibition doors open", team="Production",
                                           release=1080, planned_finish=1080, duration=0, is_milestone=True,
                                           assignee=accounts["manager"])
            opening.predecessors.add(booths)
        self.stdout.write(self.style.SUCCESS("Taalmel demo accounts and events are ready."))
