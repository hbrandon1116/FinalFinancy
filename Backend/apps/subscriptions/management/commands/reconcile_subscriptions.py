from django.core.management.base import BaseCommand

from django.db import transaction

from apps.common import dates
from ._guards import require_apply_confirmation
from apps.common.models import AdminAuditLog
from apps.subscriptions.models import Subscription, SubscriptionEvent, SubscriptionExtension, SubscriptionPayment
from apps.subscriptions.services.subscriptions import snapshot_subscription


def _approved_payments(subscription):
    return list(
        SubscriptionPayment.objects.filter(subscription=subscription, status=SubscriptionPayment.Status.APPROVED)
        .order_by('period_start', 'approved_at', 'created_at')
    )


def _expected_coverage(subscription):
    """Deterministic coverage projection.

    Base coverage comes from approved payments. Then extensions are replayed in
    chronological order. If extension chain is inconsistent, return (None, None, None, True)
    to force manual review.
    """
    approved = _approved_payments(subscription)
    if not approved:
        base_start = base_end = base_anchor = None
    else:
        base_start = approved[0].period_start
        base_end = approved[-1].period_end
        base_anchor = approved[-1].anchor_day_after

    extensions = list(subscription.extensions.order_by('created_at', 'id'))
    if not extensions:
        return base_start, base_end, base_anchor, False

    # Replay extension chain. Any broken chain => manual review.
    current_start, current_end = base_start, base_end
    for ext in extensions:
        if current_start != ext.previous_coverage_start or current_end != ext.previous_coverage_end:
            return None, None, None, True
        current_start = ext.new_coverage_start
        current_end = ext.new_coverage_end
        # basic sanity
        if current_start is None or current_end is None or current_end < current_start:
            return None, None, None, True
    return current_start, current_end, (current_end.day if current_end else None), False


def _expected_status(subscription, coverage_end, today):
    if subscription.status == Subscription.Status.SUSPENDED:
        return Subscription.Status.SUSPENDED
    if subscription.status == Subscription.Status.CANCELED:
        return Subscription.Status.CANCELED
    if coverage_end is None:
        return Subscription.Status.PENDING
    if today > coverage_end:
        return Subscription.Status.EXPIRED
    return Subscription.Status.ACTIVE


class Command(BaseCommand):
    help = 'Detect subscription inconsistencies. Default: read-only dry-run. --apply only fixes safe deterministic cases.'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true', help='Apply only safe deterministic fixes.')
        parser.add_argument('--dry-run', action='store_true', help='Explicit dry-run (default).')
        parser.add_argument('--subscription-id', help='Limit to one subscription UUID.')
        parser.add_argument('--confirm-target', default='', help='Required with --apply. Must match configured DB name.')

    def handle(self, *args, **options):
        apply = bool(options.get('apply'))
        dry_run = bool(options.get('dry_run')) or not apply
        require_apply_confirmation(apply=apply and not dry_run, confirm_target=options.get('confirm_target',''), stdout=self.stdout)
        today = dates.business_today()

        qs = Subscription.objects.select_related('user').order_by('id')
        if options.get('subscription_id'):
            qs = qs.filter(pk=options['subscription_id'])

        checked = inconsistent = fixed = manual = 0
        for sub in qs:
            checked += 1
            exp_start, exp_end, exp_anchor, chain_broken = _expected_coverage(sub)
            exp_status = _expected_status(sub, exp_end, today) if not chain_broken else None
            issues = []
            is_manual = chain_broken

            if chain_broken:
                issues.append('extension/payment coverage chain is inconsistent (manual review)')
            else:
                if sub.coverage_start != exp_start:
                    issues.append(f'coverage_start db={sub.coverage_start} expected={exp_start}')
                if sub.coverage_end != exp_end:
                    issues.append(f'coverage_end db={sub.coverage_end} expected={exp_end}')
                if sub.billing_anchor_day != exp_anchor:
                    issues.append(f'billing_anchor_day db={sub.billing_anchor_day} expected={exp_anchor}')
                if sub.status != exp_status and sub.status != Subscription.Status.CANCELED:
                    issues.append(f'status db={sub.status} expected={exp_status}')

            if sub.status == Subscription.Status.CANCELED and (sub.coverage_start or sub.coverage_end or _approved_payments(sub)):
                # canceled with financial/coverage traces is report-only
                if 'canceled subscription has coverage/payments (manual review)' not in issues:
                    is_manual = True
                    issues.append('canceled subscription has coverage/payments (manual review)')
            if sub.status == Subscription.Status.ACTIVE and exp_end is None and not chain_broken:
                is_manual = True
                issues.append('active subscription without approved coverage (manual review)')

            # If extensions exist, do not auto-apply coverage rewrites; require manual review.
            has_extensions = sub.extensions.exists()
            if has_extensions and not chain_broken:
                # Allow only pure status expiration fix when coverage dates already match expected projection.
                coverage_matches = (sub.coverage_start, sub.coverage_end, sub.billing_anchor_day) == (exp_start, exp_end, exp_anchor)
                status_only_expiration = coverage_matches and sub.status in {Subscription.Status.ACTIVE, Subscription.Status.PENDING} and exp_status == Subscription.Status.EXPIRED
                if not status_only_expiration and any(i.startswith(('coverage_start', 'coverage_end', 'billing_anchor_day')) for i in issues):
                    is_manual = True
                    issues.append('subscription has extensions; coverage mismatch requires manual review')

            if not issues:
                continue

            inconsistent += 1
            self.stdout.write(f'INCONSISTENT subscription={sub.id} user={sub.user_id} manual={is_manual} issues={issues}')
            if is_manual:
                manual += 1
                continue
            if dry_run:
                continue

            with transaction.atomic():
                locked = Subscription.objects.select_for_update().get(pk=sub.id)
                exp_start, exp_end, exp_anchor, chain_broken = _expected_coverage(locked)
                if chain_broken:
                    manual += 1
                    self.stdout.write(self.style.WARNING(f'SKIPPED manual (chain broken on lock) subscription={locked.id}'))
                    continue
                exp_status = _expected_status(locked, exp_end, today)
                before = snapshot_subscription(locked)
                changed = False
                has_extensions_locked = locked.extensions.exists()
                coverage_matches = (locked.coverage_start, locked.coverage_end, locked.billing_anchor_day) == (exp_start, exp_end, exp_anchor)

                if locked.status == Subscription.Status.SUSPENDED:
                    # Never change suspended status. Only safe when no extensions and coverage clearly derived from payments.
                    if not has_extensions_locked and not coverage_matches:
                        locked.coverage_start = exp_start
                        locked.coverage_end = exp_end
                        locked.billing_anchor_day = exp_anchor
                        locked.save(update_fields=['coverage_start', 'coverage_end', 'billing_anchor_day', 'updated_at'])
                        changed = True
                elif locked.status != Subscription.Status.CANCELED:
                    # Safe auto-fix: pure expiration when coverage already matches projection.
                    status_only_expiration = coverage_matches and locked.status in {Subscription.Status.ACTIVE, Subscription.Status.PENDING} and exp_status == Subscription.Status.EXPIRED
                    if status_only_expiration:
                        locked.status = Subscription.Status.EXPIRED
                        locked.save(update_fields=['status', 'updated_at'])
                        changed = True
                    elif not has_extensions_locked and (locked.coverage_start, locked.coverage_end, locked.billing_anchor_day, locked.status) != (exp_start, exp_end, exp_anchor, exp_status):
                        # No extensions: projection is payment-derived and deterministic.
                        locked.coverage_start = exp_start
                        locked.coverage_end = exp_end
                        locked.billing_anchor_day = exp_anchor
                        locked.status = exp_status
                        locked.save(update_fields=['coverage_start', 'coverage_end', 'billing_anchor_day', 'status', 'updated_at'])
                        changed = True
                    elif has_extensions_locked and not coverage_matches:
                        # Extension-aware mismatch: manual only.
                        manual += 1
                        self.stdout.write(self.style.WARNING(f'SKIPPED manual (extensions present) subscription={locked.id}'))
                        continue

                if changed:
                    after = snapshot_subscription(locked)
                    if before['status'] != Subscription.Status.EXPIRED and locked.status == Subscription.Status.EXPIRED:
                        SubscriptionEvent.objects.create(
                            subscription=locked,
                            actor=None,
                            actor_type=SubscriptionEvent.ActorType.SYSTEM,
                            event_type=SubscriptionEvent.EventType.SUBSCRIPTION_EXPIRED,
                            message='Reconciliaci?n: suscripci?n marcada como vencida por cobertura expirada.',
                            metadata={'before': before, 'after': after, 'source': 'reconcile_subscriptions'},
                        )
                    reason = 'Reconciliaci?n autom?tica determinista (fase 4.2)'
                    # Persistent audit (requires migration adding SUBSCRIPTION_RECONCILED action).
                    AdminAuditLog.objects.create(
                        actor=None,
                        action=AdminAuditLog.Action.SUBSCRIPTION_RECONCILED,
                        target_type=AdminAuditLog.TargetType.SUBSCRIPTION,
                        target_id=str(locked.id),
                        reason=reason,
                        before=before,
                        after=after,
                    )
                    fixed += 1
                    self.stdout.write(self.style.SUCCESS(f'FIXED subscription={locked.id} before={before} after={after}'))

        mode = 'DRY-RUN' if dry_run else 'APPLY'
        self.stdout.write(self.style.WARNING(f'{mode} complete. checked={checked} inconsistent={inconsistent} fixed={fixed} manual={manual}'))
