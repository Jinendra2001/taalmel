import os
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from operations.models import Asset, AuditEntry, BudgetEntry, ClientRelease, Event, Membership, Task


SANGEET = "Mehta Sangeet"
EXPO = "Bharat Design Expo"


class Command(BaseCommand):
    help = "Create a synthetic sangeet, an expo and scoped Taalmel demo accounts."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help="Reset the two synthetic events to their starting state.")

    @transaction.atomic
    def handle(self, *args, **options):
        if options["reset"]:
            Event.objects.filter(name__in=[SANGEET, EXPO]).delete()
        password = os.environ.get("TAALMEL_DEMO_PASSWORD", "taalmel-demo")
        accounts = {}
        for username, first_name, last_name in [
            ("worker", "Aman", "Shah"), ("lead", "Neha", "Kapoor"), ("manager", "Riya", "Sharma"),
            ("owner", "Arjun", "Rao"), ("client", "Anaya", "Mehta"), ("photo", "Ishaan", "Verma"),
        ]:
            user, created = get_user_model().objects.get_or_create(username=username, defaults={"first_name": first_name, "last_name": last_name})
            if created or options["reset"]:
                user.set_password(password)
                user.save(update_fields=["password"])
            accounts[username] = user

        wedding, created = Event.objects.get_or_create(name=SANGEET, defaults={
            "venue": "The Courtyard, Jaipur", "event_date": timezone.localdate(), "clock": 1063, "budget_total": 120000,
        })
        if created:
            self.populate_wedding(wedding, accounts)

        expo, created = Event.objects.get_or_create(name=EXPO, defaults={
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

    def populate_wedding(self, event, users):
        teams = {"worker": "Transport", "lead": "Photography", "manager": "Production", "photo": "Photography"}
        Membership.objects.bulk_create([
            Membership(event=event, user=user, role="worker" if username == "photo" else username, team=teams.get(username, ""))
            for username, user in users.items()
        ])

        def create(code, title, team, assignee, release, finish, duration, **extra):
            return Task.objects.create(event=event, code=code, title=title, team=team, assignee=users[assignee],
                                       release=release, planned_finish=finish, duration=duration, **extra)

        transport = create("TR-01", "Transport handover", "Transport", "worker", 1040, 1070, 30,
                           aliases=["transport", "couple arrival", "pickup", "gaadi"], state=Task.State.IN_PROGRESS,
                           assigned_at=1030, actual_start=1040, progress_at=1060, progress=65, acknowledged_at=1035)
        portraits = create("PH-01", "Couple portraits", "Photography", "lead", 1070, 1080, 10,
                           aliases=["portraits", "photos", "couple shots"], assigned_at=1061)
        sound = create("AV-01", "Sound check", "Production", "manager", 1045, 1060, 15,
                       aliases=["sound", "av"], state=Task.State.DONE, actual_start=1045, actual_finish=1060,
                       assigned_at=1035, progress_at=1060, progress=100, acknowledged_at=1040)
        stage = create("ST-01", "Stage cue", "Production", "manager", 1080, 1085, 5,
                       aliases=["stage", "cue"], assigned_at=1061)
        entrance = create("MS-01", "Grand entrance", "Production", "manager", 1085, 1085, 0,
                          is_milestone=True, aliases=["entrance", "welcome"])
        portraits.predecessors.add(transport)
        stage.predecessors.add(portraits, sound)
        entrance.predecessors.add(stage)

        ClientRelease.objects.create(event=event, time=1085, title=entrance.title,
                                     note="We look forward to welcoming you.", next_check_in=1070, published_at=1055)
        Asset.objects.create(event=event, name="Camera tripod kit", team="Photography", custodian=users["lead"],
                             due=1110, due_date=event.event_date)
        Asset.objects.create(event=event, name="Modular stage", team="Production", custodian=users["manager"],
                             due=660, due_date=event.event_date + timedelta(days=1))
        BudgetEntry.objects.bulk_create([
            BudgetEntry(event=event, label="Venue and lighting", amount=62000, recorded_at=1020, paid_at=1025),
            BudgetEntry(event=event, label="Photography", amount=24000, recorded_at=1030),
        ])
        AuditEntry.objects.bulk_create([
            AuditEntry(event=event, actor=users["manager"], action="publish", note="Planned milestone shared", event_time=1055),
            AuditEntry(event=event, actor=users["manager"], task=sound, action="done", note="Sound check confirmed", event_time=1060),
            AuditEntry(event=event, actor=users["worker"], task=transport, action="update", note="Transport on plan", event_time=1060),
        ])
