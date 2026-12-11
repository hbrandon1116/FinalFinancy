# Proposed migration (Fase 4.2) - NOT EXECUTED.
# Justification: add explicit audit action for automatic reconciliation corrections.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('common', '0003_phase1_subscription_models'),
    ]

    operations = [
        migrations.AlterField(
            model_name='adminauditlog',
            name='action',
            field=models.CharField(choices=[('user_created', 'Usuario creado'), ('user_updated', 'Usuario actualizado'), ('user_deactivated', 'Usuario desactivado'), ('user_reactivated', 'Usuario reactivado'), ('role_changed', 'Rol cambiado'), ('password_reset_issued', 'Reset emitido'), ('password_reset_completed', 'Reset completado'), ('password_changed', 'Contrase?a cambiada'), ('terms_accepted', 'T?rminos aceptados'), ('subscription_suspended', 'Suscripci?n suspendida'), ('subscription_reactivated', 'Suscripci?n reactivada'), ('subscription_extended', 'Suscripci?n extendida'), ('subscription_canceled', 'Suscripci?n cancelada'), ('subscription_reconciled', 'Suscripci?n reconciliada'), ('payment_recorded', 'Pago registrado'), ('payment_approved', 'Pago aprobado'), ('payment_rejected', 'Pago rechazado'), ('payment_voided', 'Pago anulado'), ('bootstrap_payment_registered', 'Pago inicial D-01 registrado'), ('price_changed', 'Precio cambiado'), ('instructions_changed', 'Instrucciones cambiadas'), ('admin_reauth_failed', 'Reautenticaci?n admin fallida')], max_length=40),
        ),
        migrations.RemoveConstraint(
            model_name='adminauditlog',
            name='common_audit_action_valid',
        ),
        migrations.AddConstraint(
            model_name='adminauditlog',
            constraint=models.CheckConstraint(condition=models.Q(('action__in', ['user_created', 'user_updated', 'user_deactivated', 'user_reactivated', 'role_changed', 'password_reset_issued', 'password_reset_completed', 'password_changed', 'terms_accepted', 'subscription_suspended', 'subscription_reactivated', 'subscription_extended', 'subscription_canceled', 'subscription_reconciled', 'payment_recorded', 'payment_approved', 'payment_rejected', 'payment_voided', 'bootstrap_payment_registered', 'price_changed', 'instructions_changed', 'admin_reauth_failed'])), name='common_audit_action_valid'),
        ),
    ]
