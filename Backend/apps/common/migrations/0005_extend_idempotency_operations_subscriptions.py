# Proposed migration (Fase 5.3) - NOT EXECUTED.
# Adds subscription idempotency operation choices/constraint.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('common', '0004_add_subscription_reconciled_audit_action'),
    ]

    operations = [
        migrations.AlterField(
            model_name='idempotencyrecord',
            name='operation',
            field=models.CharField(choices=[('create_income_expense', 'Crear ingreso o gasto'), ('create_savings_transfer', 'Crear aporte a ahorro'), ('create_savings_withdrawal', 'Crear retiro del fondo'), ('create_subscription_extension', 'Crear extensi?n de suscripci?n'), ('report_subscription_payment', 'Reportar pago de suscripci?n'), ('register_subscription_admin_payment', 'Registrar pago admin de suscripci?n')], max_length=40),
        ),
        migrations.RemoveConstraint(
            model_name='idempotencyrecord',
            name='common_idempotency_operation_valid',
        ),
        migrations.AddConstraint(
            model_name='idempotencyrecord',
            constraint=models.CheckConstraint(condition=models.Q(('operation__in', ['create_income_expense', 'create_savings_transfer', 'create_savings_withdrawal', 'create_subscription_extension', 'report_subscription_payment', 'register_subscription_admin_payment'])), name='common_idempotency_operation_valid'),
        ),
    ]
