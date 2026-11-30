from django.contrib import admin

from .models import AuditEvent


@admin.register(AuditEvent)
class AuditEventAdmin(admin.ModelAdmin):
    list_display = (
        "action",
        "result",
        "object_type",
        "object_id",
        "actor",
        "created_at",
    )
    list_filter = ("action", "result")
    search_fields = ("object_type", "object_id", "actor__username")
    readonly_fields = (
        "actor",
        "action",
        "result",
        "object_type",
        "object_id",
        "details",
        "created_at",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
