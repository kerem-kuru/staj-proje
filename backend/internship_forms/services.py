"""Staj evrakı teslim Google Form'u: adres doğrulama ve belge tamamlanınca otomatik doldurma.

Akış:
  1. Öğrenci form adresini girer -> `FormSubmissionService.attach()`:
       a. biçim kontrolü (docs.google.com/forms/d/e/.../viewform ya da forms.gle/...),
       b. form indirilir, herkese açık mı ve yanıt kabul ediyor mu bakılır,
       c. soru başlıkları `FORM_COLUMNS` ile eşleştirilir; eksik sütun ya da sistemin
          dolduramayacağı zorunlu soru varsa adres reddedilir (arayüz pop-up uyarı gösterir).
  2. Yönetici belgeyi "Tamamlandı" yapınca `submit()` arka planda çalışır; Ek-16'dan okunan
     bilgiler forma gönderilir, sonuç (gönderildi / hata mesajı) kaydedilir.

Google'a bağlanan kısım `FormGateway` arkasındadır; testler ağ kullanmadan sahte geçitle çalışır.
"""
import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import date
from typing import TYPE_CHECKING, Any

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .columns import FORM_COLUMNS, FormColumn, match_column
from .google_forms import (
    FormDefinition,
    FormQuestion,
    GoogleFormError,
    HttpClient,
    UrllibClient,
    load_form,
    submit,
)
from .models import GoogleFormDelivery, GoogleFormSubmission, SubmissionStatus

if TYPE_CHECKING:
    from documents.models import Document

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class MatchedForm:
    definition: FormDefinition
    mapping: tuple[tuple[FormQuestion, FormColumn], ...]


class FormGateway(ABC):
    """Form sağlayıcısı soyutlaması; Google Forms dışında bir sağlayıcıya geçmek yeni bir alt sınıftır."""

    @abstractmethod
    def load(self, url: str) -> FormDefinition: ...

    @abstractmethod
    def send(self, form: FormDefinition, answers: list[tuple[FormQuestion, str | date]]) -> None: ...


class GoogleFormsGateway(FormGateway):
    def __init__(self, client: HttpClient | None = None) -> None:
        self._client = client or UrllibClient(timeout=settings.GOOGLE_FORM["TIMEOUT_SECONDS"])

    def load(self, url: str) -> FormDefinition:
        return load_form(url, self._client)

    def send(self, form: FormDefinition, answers: list[tuple[FormQuestion, str | date]]) -> None:
        submit(form, answers, self._client)


def match_form(definition: FormDefinition) -> MatchedForm:
    """Soruları sütunlarla eşleştirir; eksik sütun ya da doldurulamayan zorunlu soru varsa hata verir."""
    mapping: list[tuple[FormQuestion, FormColumn]] = []
    taken: set[str] = set()
    unknown_required: list[str] = []
    for question in definition.questions:
        column = match_column(question.title, taken) if question.fillable else None
        if column is None:
            if question.required:
                unknown_required.append(question.title)
            continue
        taken.add(column.key)
        mapping.append((question, column))

    missing = [column.title for column in FORM_COLUMNS if column.key not in taken]
    problems = []
    if missing:
        problems.append("Formda şu sütunlar (sorular) bulunmalı: " + ", ".join(missing) + ".")
    if unknown_required:
        problems.append(
            "Şu zorunlu sorular sistem tarafından doldurulamaz (kısa yanıt/paragraf/tarih türünde ve "
            "tanınan bir başlıkta olmalı): " + ", ".join(f"'{title}'" for title in unknown_required) + "."
        )
    if problems:
        raise GoogleFormError(" ".join(problems))
    return MatchedForm(definition, tuple(mapping))


def build_answers(document: "Document", matched: MatchedForm) -> list[tuple[FormQuestion, str | date]]:
    data: dict[str, Any] = document.extracted_data or {}
    answers: list[tuple[FormQuestion, str | date]] = []
    for question, column in matched.mapping:
        value = column.value(data, document.student)
        if value in (None, ""):
            continue
        answers.append((question, value))
    return answers


class FormSubmissionService:
    def __init__(self, gateway: FormGateway | None = None) -> None:
        self._gateway = gateway

    @property
    def gateway(self) -> FormGateway:
        if self._gateway is None:
            self._gateway = GoogleFormsGateway()
        return self._gateway

    def validate_url(self, url: str) -> MatchedForm:
        """Adres geçersizse GoogleFormError (mesajı pop-up'ta gösterilir)."""
        return match_form(self.gateway.load(url))

    def attach(self, document: "Document", url: str) -> GoogleFormSubmission:
        matched = self.validate_url(url)
        submission, _ = GoogleFormSubmission.objects.update_or_create(
            document=document,
            defaults={
                "form_url": url.strip(),
                "form_title": matched.definition.title[:255],
                "status": SubmissionStatus.WAITING,
                "message": "Form doğrulandı; belge Tamamlandı statüsüne geçince bilgiler forma gönderilecek.",
                "sent_answers": {},
                "sent_at": None,
            },
        )
        return submission

    def has_pending(self, document: "Document") -> bool:
        return GoogleFormSubmission.objects.filter(document=document).exclude(status=SubmissionStatus.SENT).exists()

    def submit_by_document_id(self, document_id: int) -> GoogleFormSubmission | None:
        submission = GoogleFormSubmission.objects.select_related("document__student").filter(document_id=document_id).first()
        return self.submit(submission) if submission else None

    def submit(self, submission: GoogleFormSubmission) -> GoogleFormSubmission:
        """Belgedeki bilgileri forma gönderir; sonuç kayda geçer, hata fırlatılmaz."""
        submission.attempts += 1
        try:
            matched = self.validate_url(submission.form_url)  # form gönderimden önce değişmiş olabilir
            answers = build_answers(submission.document, matched)
            self.gateway.send(matched.definition, answers)
        except GoogleFormError as exc:
            logger.warning("Google Form gönderilemedi (belge #%s): %s", submission.document_id, exc)
            submission.status = SubmissionStatus.FAILED
            submission.message = str(exc)
        else:
            submission.status = SubmissionStatus.SENT
            submission.message = f"{len(answers)} soru yanıtlanarak forma gönderildi."
            submission.sent_answers = {
                question.title: value.strftime("%d.%m.%Y") if isinstance(value, date) else value
                for question, value in answers
            }
            submission.sent_at = timezone.now()
        with transaction.atomic():
            submission.save()
            if submission.status == SubmissionStatus.SENT:
                GoogleFormDelivery.objects.create(
                    submission=submission,
                    form_url=submission.form_url,
                    form_title=submission.form_title,
                    answers=submission.sent_answers,
                    sent_at=submission.sent_at,
                )
        return submission
