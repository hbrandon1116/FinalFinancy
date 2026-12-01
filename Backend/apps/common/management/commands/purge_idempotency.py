"""Delete expired idempotency records (schedule it, e.g. hourly)."""

from django.core.management.base import BaseCommand

from apps.common.idempotency import purge_expired_records


class Command(BaseCommand):
    help = "Elimina los registros de idempotencia vencidos."

    def handle(self, *args, **options):
        deleted = purge_expired_records()
        self.stdout.write(f"Registros eliminados: {deleted}")
