# Proposed migration (Fase 5.5) - NOT EXECUTED.
# Allows expires_at=NULL for permanent idempotency records (subscription extensions).
# Policy: extension=no expiry, subscription payments=365d, movement ops=24h.

import django.db.models.expressions
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("common", "0005_extend_idempotency_operations_subscriptions"),
    ]

    operations = [
        migrations.AlterField(
            model_name="idempotencyrecord",
            name="expires_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.RemoveConstraint(
            model_name="idempotencyrecord",
            name="common_idempotency_expiry_after_creation",
        ),
        migrations.AddConstraint(
            model_name="idempotencyrecord",
            constraint=models.CheckConstraint(
                condition=models.Q(("expires_at__isnull", True)) | models.Q(("expires_at__gt", django.db.models.expressions.F("created_at"))),
                name="common_idempotency_expiry_after_creation",
            ),
        ),
    ]
