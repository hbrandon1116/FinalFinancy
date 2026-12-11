import json
from pathlib import Path

from django.core.management.base import BaseCommand

from apps.subscriptions.services.bootstrap import bootstrap_d01
from ._guards import require_apply_confirmation


class Command(BaseCommand):
    help = 'Bootstrap D-01 for exactly 2 existing users (dry-run by default). DOES NOT run in production.'

    def add_arguments(self, parser):
        parser.add_argument('--manifest', required=True, help='Path to JSON manifest (outside repo).')
        parser.add_argument('--apply', action='store_true', help='Apply changes. Default is dry-run.')
        parser.add_argument('--dry-run', action='store_true', help='Explicit dry-run (default).')
        parser.add_argument('--confirm-real-payment', action='store_true', help='Required with --apply. Confirms real payment was received for both accounts.')
        parser.add_argument('--confirm', default='', help='Must be APPLY_D01 when using --apply.')
        parser.add_argument('--confirm-target', default='', help='Required with --apply. Must match configured DB name.')

    def handle(self, *args, **options):
        apply = bool(options.get('apply'))
        dry_run = bool(options.get('dry_run')) or not apply
        manifest_path = Path(options['manifest'])
        if not manifest_path.exists():
            raise SystemExit(f'Manifest not found: {manifest_path}')
        manifest = json.loads(manifest_path.read_text(encoding='utf-8'))

        if apply:
            if options.get('confirm') != 'APPLY_D01':
                raise SystemExit('Refusing to apply: pass --confirm APPLY_D01')
            if not options.get('confirm_real_payment'):
                raise SystemExit('Refusing to apply: pass --confirm-real-payment after verifying real payments.')
            require_apply_confirmation(apply=True, confirm_target=options.get('confirm_target',''), stdout=self.stdout)

        result = bootstrap_d01(manifest=manifest, apply=apply and not dry_run, confirm_real_payment=bool(options.get('confirm_real_payment')))
        mode = 'DRY-RUN' if dry_run or not apply else 'APPLY'
        self.stdout.write(self.style.WARNING(f'D01 {mode} result:'))
        self.stdout.write(json.dumps(result, ensure_ascii=False, indent=2, default=str))
