from math import sqrt

from django.contrib.auth.models import User
from django.db import models


class ReferenceInfo(models.Model):
    PRESSURE_TYPES = [
        ('relative', 'Pression relative'),
        ('absolue', 'Pression absolue'),
    ]

    labo = models.CharField(max_length=160, blank=True)
    instrument = models.CharField(max_length=220, blank=True)
    grandeur = models.CharField(max_length=20, choices=PRESSURE_TYPES, default='relative')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Configuration'
        verbose_name_plural = 'Configuration'

    def __str__(self):
        return self.labo or 'Configuration comparaison'


class PressurePoint(models.Model):
    nominal = models.DecimalField(max_digits=10, decimal_places=3)
    reference_value = models.DecimalField(max_digits=10, decimal_places=3)
    reference_uncertainty = models.DecimalField(max_digits=10, decimal_places=4)
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['order', 'nominal']

    def __str__(self):
        return f'{self.nominal:g} bar'


class Participant(models.Model):
    name = models.CharField(max_length=160)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at', 'name']

    def __str__(self):
        return self.name


class LaboratoryProfile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='laboratory_profile')
    laboratory_name = models.CharField(max_length=180, blank=True)
    manager_name = models.CharField(max_length=160, blank=True)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=40, blank=True)
    address = models.CharField(max_length=260, blank=True)
    accreditation_number = models.CharField(max_length=80, blank=True)
    notes = models.TextField(blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.laboratory_name or self.user.username


class Notification(models.Model):
    LEVELS = [
        ('info', 'Information'),
        ('warning', 'A surveiller'),
        ('danger', 'Important'),
        ('success', 'Succes'),
    ]

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='notifications')
    title = models.CharField(max_length=160)
    message = models.TextField()
    level = models.CharField(max_length=20, choices=LEVELS, default='info')
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return self.title


class Measurement(models.Model):
    participant = models.ForeignKey(Participant, on_delete=models.CASCADE, related_name='measurements')
    point = models.ForeignKey(PressurePoint, on_delete=models.CASCADE, related_name='measurements')
    value = models.DecimalField(max_digits=10, decimal_places=4, null=True, blank=True)
    uncertainty = models.DecimalField(max_digits=10, decimal_places=4, null=True, blank=True)

    class Meta:
        unique_together = ('participant', 'point')
        ordering = ['participant', 'point']

    @property
    def result(self):
        if self.value is None:
            return None

        measured = float(self.value)
        reference = float(self.point.reference_value)
        ref_uncertainty = float(self.point.reference_uncertainty)
        lab_uncertainty = float(self.uncertainty or 0)
        difference = measured - reference
        combined = sqrt(ref_uncertainty ** 2 + lab_uncertainty ** 2)

        if combined <= 0:
            en_score = None
            compliant = None
        else:
            en_score = difference / combined
            compliant = abs(en_score) <= 1

        return {
            'difference': round(difference, 3),
            'en_score': None if en_score is None else round(en_score, 2),
            'compliant': compliant,
        }

    def __str__(self):
        return f'{self.participant} - {self.point}'

# Create your models here.
