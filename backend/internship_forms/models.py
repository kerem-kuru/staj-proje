from django.db import models


class SubmissionStatus(models.TextChoices):
    WAITING = "BEKLIYOR", "Belge tamamlanınca gönderilecek"
    SENT = "GONDERILDI", "Gönderildi"
    FAILED = "HATA", "Gönderilemedi"


class GoogleFormSubmission(models.Model):
    """Öğrencinin bir başvuru için girdiği staj evrakı teslim formu ve gönderim durumu."""

    document = models.OneToOneField(
        "documents.Document", verbose_name="belge", on_delete=models.CASCADE, related_name="google_form"
    )
    form_url = models.URLField("form adresi", max_length=500)
    form_title = models.CharField("form başlığı", max_length=255, blank=True)
    status = models.CharField("durum", max_length=12, choices=SubmissionStatus.choices, default=SubmissionStatus.WAITING)
    message = models.TextField("son mesaj", blank=True)
    sent_answers = models.JSONField("gönderilen yanıtlar", default=dict, blank=True)
    sent_at = models.DateTimeField("gönderim zamanı", null=True, blank=True)
    attempts = models.PositiveSmallIntegerField("deneme sayısı", default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Google Form gönderimi"
        verbose_name_plural = "Google Form gönderimleri"

    def __str__(self) -> str:
        return f"{self.document_id} - {self.get_status_display()}"
