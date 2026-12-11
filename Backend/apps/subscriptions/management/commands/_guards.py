import os

from django.conf import settings
from django.core.management.base import CommandError


def describe_target_db() -> str:
    db = settings.DATABASES.get('default', {})
    name = db.get('NAME') or '(unknown)'
    host = db.get('HOST') or '(local/socket)'
    port = db.get('PORT') or '(default)'
    engine = db.get('ENGINE') or '(unknown)'
    return f'engine={engine} host={host} port={port} db={name}'


def require_apply_confirmation(*, apply: bool, confirm_target: str, stdout) -> None:
    if not apply:
        return
    db = settings.DATABASES.get('default', {})
    name = str(db.get('NAME') or '')
    test_name = str((db.get('TEST') or {}).get('NAME') or '')
    allowed = {v for v in (name, test_name) if v}
    stdout.write(f'TARGET DB (minimal): {describe_target_db()}')
    if os.getenv('ALLOW_SUBSCRIPTION_MUTATION_COMMANDS', '').lower() != 'yes':
        raise CommandError('Refusing --apply: ALLOW_SUBSCRIPTION_MUTATION_COMMANDS=yes is required for authorized environments.')
    if not confirm_target:
        raise CommandError('Refusing --apply without --confirm-target <db_name>.')
    if confirm_target not in allowed:
        raise CommandError('Refusing --apply: --confirm-target does not match configured DB name.')
