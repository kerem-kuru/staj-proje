from django.contrib import admin

from .models import GoogleFormDelivery, GoogleFormSubmission


class GoogleFormDeliveryInline(admin.TabularInline):
    model = GoogleFormDelivery
    extra = 0
    can_delete = False
    readonly_fields = ("sent_at", "form_title", "form_url", "answers")


@admin.register(GoogleFormSubmission)
class GoogleFormSubmissionAdmin(admin.ModelAdmin):
    list_display = ("document", "status", "form_title", "sent_at", "attempts")
    list_filter = ("status",)
    inlines = [GoogleFormDeliveryInline]
