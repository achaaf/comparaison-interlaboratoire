from django.contrib import admin

from .models import LaboratoryProfile, Measurement, Notification, Participant, PressurePoint, ReferenceInfo


@admin.register(ReferenceInfo)
class ReferenceInfoAdmin(admin.ModelAdmin):
    list_display = ('labo', 'instrument', 'grandeur', 'updated_at')


@admin.register(PressurePoint)
class PressurePointAdmin(admin.ModelAdmin):
    list_display = ('nominal', 'reference_value', 'reference_uncertainty', 'order')
    list_editable = ('reference_value', 'reference_uncertainty', 'order')


@admin.register(Participant)
class ParticipantAdmin(admin.ModelAdmin):
    list_display = ('name', 'created_at')
    search_fields = ('name',)


@admin.register(Measurement)
class MeasurementAdmin(admin.ModelAdmin):
    list_display = ('participant', 'point', 'value', 'uncertainty')
    list_filter = ('participant', 'point')


@admin.register(LaboratoryProfile)
class LaboratoryProfileAdmin(admin.ModelAdmin):
    list_display = ('laboratory_name', 'user', 'manager_name', 'email', 'updated_at')
    search_fields = ('laboratory_name', 'manager_name', 'email')


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ('title', 'user', 'level', 'is_read', 'created_at')
    list_filter = ('level', 'is_read', 'created_at')
    search_fields = ('title', 'message', 'user__username')

# Register your models here.
