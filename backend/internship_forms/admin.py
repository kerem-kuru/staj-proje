from django.contrib import admin

from .models import GoogleFormSubmission


@admin.register(GoogleFormSubmission)
class GoogleFormSubmissionAdmin(admin.ModelAdmin):
    list_display = ("document", "status", "form_title", "sent_at", "attempts")
    list_filter = ("status",)
