from django.core.management.base import BaseCommand

from django.db import transaction

from apps.subscriptions.models import Subscription, SubscriptionPlan
from apps.subscriptions.services.subscriptions import create_pending_subscription
from apps.users.models import User

from ._guards import require_apply_confirmation


class Command(BaseCommand):
    help = 'Backfill missing Subscription rows as pending. Default: dry-run. Does NOT run bootstrap D-01.'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true', help='Create missing pending subscriptions.')
        parser.add_argument('--dry-run', action='store_true', help='Explicit dry-run (default).')
        parser.add_argument('--plan-id', help='Optional plan UUID to use (defaults to active plan).')
        parser.add_argument('--confirm-target', default='', help='Required with --apply. Must match configured DB name.')

    def handle(self, *args, **options):
        apply = bool(options.get('apply'))
        dry_run = bool(options.get('dry_run')) or not apply
        require_apply_confirmation(apply=apply and not dry_run, confirm_target=options.get('confirm_target',''), stdout=self.stdout)
        plan = None
        if options.get('plan_id'):
            plan = SubscriptionPlan.objects.get(pk=options['plan_id'])
        elif apply:
            plan = SubscriptionPlan.objects.filter(is_active=True).order_by('-created_at').first()
            if plan is None:
                raise SystemExit('No active subscription plan found.')

        missing = User.objects.filter(subscription__isnull=True).order_by('date_joined', 'id')
        total = missing.count()
        staff_count = missing.filter(is_staff=True).count()
        super_count = missing.filter(is_superuser=True).count()
        self.stdout.write(f'missing_subscriptions={total} staff={staff_count} superusers={super_count}')

        if dry_run:
            self.stdout.write(self.style.WARNING('DRY-RUN (no changes applied). Use --apply to create pending subscriptions.'))
            for u in missing[:100]:
                self.stdout.write(f'- user={u.id} email={u.email} is_staff={u.is_staff} is_superuser={u.is_superuser}')
            if total > 100:
                self.stdout.write(f'... {total-100} more')
            return

        created = 0
        with transaction.atomic():
            for user in missing.select_for_update():
                sub = create_pending_subscription(user=user, plan=plan, actor=None, reason='backfill')
                if sub:
                    created += 1
        self.stdout.write(self.style.SUCCESS(f'Backfill applied. created_or_existing_processed={created} total_missing_before={total}'))
