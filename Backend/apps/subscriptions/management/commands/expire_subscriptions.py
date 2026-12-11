from django.core.management.base import BaseCommand

from apps.common import dates
from apps.subscriptions.models import Subscription
from apps.subscriptions.services.expiration import expire_due_subscriptions

from ._guards import require_apply_confirmation


class Command(BaseCommand):
    help = 'Expire due subscriptions (idempotent). Default is dry-run.'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true', help='Apply changes. Without this flag, dry-run only.')
        parser.add_argument('--dry-run', action='store_true', help='Explicit dry-run (default behavior).')
        parser.add_argument('--confirm-target', default='', help='Required with --apply. Must match configured DB name.')

    def handle(self, *args, **options):
        apply = bool(options.get('apply'))
        dry_run = bool(options.get('dry_run')) or not apply
        require_apply_confirmation(apply=apply and not dry_run, confirm_target=options.get('confirm_target',''), stdout=self.stdout)
        today = dates.business_today()

        qs = Subscription.objects.filter(
            status__in=[Subscription.Status.ACTIVE, Subscription.Status.PENDING],
            coverage_end__isnull=False,
            coverage_end__lt=today,
        ).order_by('id')
        candidates = list(qs.values_list('id', 'user_id', 'status', 'coverage_end'))

        if dry_run:
            self.stdout.write(self.style.WARNING('DRY-RUN (no changes applied). Use --apply to execute.'))
            self.stdout.write(f'today={today.isoformat()} candidates={len(candidates)}')
            for sid, uid, st, end in candidates[:50]:
                self.stdout.write(f'- subscription={sid} user={uid} status={st} coverage_end={end}')
            if len(candidates) > 50:
                self.stdout.write(f'... {len(candidates)-50} more')
            return

        result = expire_due_subscriptions(today=today)
        self.stdout.write(self.style.SUCCESS('Expiration applied.'))
        self.stdout.write(str(result))
