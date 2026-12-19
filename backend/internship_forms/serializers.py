from rest_framework import serializers

from .models import GoogleFormSubmission


class GoogleFormSubmissionSerializer(serializers.ModelSerializer):
    status_display = serializers.CharField(source="get_status_display", read_only=True)

    class Meta:
        model = GoogleFormSubmission
        fields = ["form_url", "form_title", "status", "status_display", "message", "sent_answers", "sent_at", "attempts"]
        read_only_fields = fields


class GoogleFormUrlSerializer(serializers.Serializer):
    form_url = serializers.CharField(max_length=500)
