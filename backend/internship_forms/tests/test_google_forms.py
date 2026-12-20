"""Google Form doğrulama ve otomatik doldurma — ağ kullanılmaz, Google'ın sayfası sahte istemciyle taklit edilir."""
import json
from datetime import date

import pytest
from rest_framework import status

from documents.models import Document
from documents.workflow import DocumentStatus
from internship_forms.columns import FORM_COLUMNS, match_column
from internship_forms.google_forms import (
    TYPE_DATE,
    TYPE_PAGE_BREAK,
    TYPE_SHORT_TEXT,
    FormQuestion,
    GoogleFormError,
    HttpClient,
    HttpResponse,
    check_url_format,
    encode_answer,
    load_form,
    parse_form,
)
from internship_forms.models import GoogleFormSubmission, SubmissionStatus
from internship_forms.services import FormSubmissionService, GoogleFormsGateway, match_form

FORM_ID = "1FAIpQLSdTestFormIdentifier0123456789"
VIEW_URL = f"https://docs.google.com/forms/d/e/{FORM_ID}/viewform"


def form_html(titles: list[tuple[str, int, bool]], page_breaks: int = 0) -> str:
    items = [[100 + i, title, None, kind, [[900 + i, None, int(required)]]] for i, (title, kind, required) in enumerate(titles)]
    items += [[500 + i, "Sayfa", None, TYPE_PAGE_BREAK] for i in range(page_breaks)]
    data = [None, ["açıklama", items, None, None, None, None, None, None, "Staj Evrakı Teslim Formu"], "/forms", "dosya"]
    return f"<html><script>var FB_PUBLIC_LOAD_DATA_ = {json.dumps(data)};</script></html>"


FULL_FORM = [(column.title, TYPE_DATE if "date" in column.key else TYPE_SHORT_TEXT, True) for column in FORM_COLUMNS]


class FakeClient(HttpClient):
    def __init__(self, html: str = "", status_code: int = 200, url: str = VIEW_URL) -> None:
        self.html, self.status_code, self.url = html, status_code, url
        self.posted: list[tuple[str, list[tuple[str, str]]]] = []

    def get(self, url: str) -> HttpResponse:
        return HttpResponse(self.status_code, self.url, self.html)

    def post(self, url: str, data: list[tuple[str, str]]) -> HttpResponse:
        self.posted.append((url, data))
        return HttpResponse(200, url, "Yanıtınız kaydedildi")


class TestUrlFormat:
    @pytest.mark.parametrize("url", [VIEW_URL, f"{VIEW_URL}?usp=sf_link", "https://forms.gle/AbC123xyz"])
    def test_accepted(self, url):
        check_url_format(url)

    @pytest.mark.parametrize(
        "url",
        ["https://example.com/form", "docs.google.com/forms/d/e/x/viewform", "https://docs.google.com/document/d/abc"],
    )
    def test_rejected(self, url):
        with pytest.raises(GoogleFormError, match="Geçerli bir Google Form adresi değil"):
            check_url_format(url)

    def test_edit_link_gets_specific_hint(self):
        with pytest.raises(GoogleFormError, match="düzenleme bağlantısı"):
            check_url_format("https://docs.google.com/forms/d/1AbCdEf/edit")


class TestParsing:
    def test_questions_and_pages(self):
        form = parse_form(form_html([("Adı Soyadı", TYPE_SHORT_TEXT, True)], page_breaks=1), FORM_ID)
        assert form.title == "Staj Evrakı Teslim Formu"
        assert form.questions == (FormQuestion(900, "Adı Soyadı", TYPE_SHORT_TEXT, True),)
        assert form.page_count == 2

    def test_not_a_form(self):
        with pytest.raises(GoogleFormError, match="Google Form değil"):
            parse_form("<html>merhaba</html>", FORM_ID)

    def test_login_required_form_is_reported(self):
        client = FakeClient(url="https://accounts.google.com/ServiceLogin?continue=...")
        with pytest.raises(GoogleFormError, match="oturum açmayı gerektiriyor"):
            load_form(VIEW_URL, client)

    def test_missing_form(self):
        with pytest.raises(GoogleFormError, match="bulunamadı"):
            load_form(VIEW_URL, FakeClient(status_code=404))


class TestColumnMatching:
    @pytest.mark.parametrize(
        ("title", "key"),
        [
            ("Öğrenci Numarası", "student_number"),
            ("OGRENCI NO", "student_number"),
            ("Öğrencinin Adı Soyadı", "full_name"),
            ("Staj yapılan yerin adı", "company"),
            ("Staj Başlangıç Tarihi", "start_date"),
            ("E-posta adresiniz", "email"),
        ],
    )
    def test_titles_match_regardless_of_case_and_accents(self, title, key):
        assert match_column(title, set()).key == key

    def test_full_form_matches_every_column(self):
        matched = match_form(parse_form(form_html(FULL_FORM), FORM_ID))
        assert {column.key for _, column in matched.mapping} == {column.key for column in FORM_COLUMNS}

    def test_missing_columns_are_listed(self):
        form = parse_form(form_html([("Adı Soyadı", TYPE_SHORT_TEXT, True)]), FORM_ID)
        with pytest.raises(GoogleFormError, match="Öğrenci Numarası.*Staj Gün Sayısı"):
            match_form(form)

    def test_unknown_required_question_blocks(self):
        form = parse_form(form_html([*FULL_FORM, ("En sevdiğiniz renk", TYPE_SHORT_TEXT, True)]), FORM_ID)
        with pytest.raises(GoogleFormError, match="'En sevdiğiniz renk'"):
            match_form(form)

    def test_unknown_optional_question_is_ignored(self):
        form = parse_form(form_html([*FULL_FORM, ("Notunuz", TYPE_SHORT_TEXT, False)]), FORM_ID)
        assert len(match_form(form).mapping) == len(FORM_COLUMNS)


class TestEncoding:
    def test_date_question_is_sent_in_three_parts(self):
        question = FormQuestion(7, "Staj Başlama Tarihi", TYPE_DATE, True)
        assert encode_answer(question, date(2027, 6, 14)) == [
            ("entry.7_year", "2027"),
            ("entry.7_month", "6"),
            ("entry.7_day", "14"),
        ]

    def test_date_in_text_question_is_turkish_format(self):
        question = FormQuestion(7, "Başlangıç", TYPE_SHORT_TEXT, True)
        assert encode_answer(question, date(2027, 6, 14)) == [("entry.7", "14.06.2027")]


@pytest.fixture
def completed_document(student_profile, valid_data) -> Document:
    document = Document.objects.create(student=student_profile, file="documents/x.pdf", original_filename="ek16.pdf")
    Document.objects.filter(pk=document.pk).update(
        status=DocumentStatus.APPROVED, extracted_data=valid_data.to_dict()
    )
    document.refresh_from_db()
    return document


@pytest.mark.django_db
class TestSubmissionService:
    def test_submit_sends_document_values(self, completed_document):
        client = FakeClient(form_html(FULL_FORM, page_breaks=1))
        service = FormSubmissionService(GoogleFormsGateway(client))
        submission = service.attach(completed_document, VIEW_URL)
        assert submission.status == SubmissionStatus.WAITING
        assert submission.form_title == "Staj Evrakı Teslim Formu"

        submission = service.submit(submission)

        assert submission.status == SubmissionStatus.SENT, submission.message
        url, data = client.posted[0]
        assert url == f"https://docs.google.com/forms/d/e/{FORM_ID}/formResponse"
        sent = dict(data)
        assert sent["entry.900"] == "220101001"  # Öğrenci Numarası
        assert sent["entry.901"] == "Ayşe Yılmaz"
        assert sent["entry.907_year"] == "2027" and sent["entry.907_day"] == "14"
        assert sent["pageHistory"] == "0,1"
        assert submission.sent_answers["Staj Yeri Adı"] == "Örnek Yazılım A.Ş."

    def test_failure_is_recorded_not_raised(self, completed_document):
        service = FormSubmissionService(GoogleFormsGateway(FakeClient(form_html(FULL_FORM))))
        submission = service.attach(completed_document, VIEW_URL)
        service._gateway = GoogleFormsGateway(FakeClient(status_code=404))

        submission = service.submit(submission)

        assert submission.status == SubmissionStatus.FAILED
        assert "bulunamadı" in submission.message


@pytest.mark.django_db
class TestApi:
    URL = "/api/documents/{}/google-form/"

    def _use_fake(self, monkeypatch, client: FakeClient) -> None:
        monkeypatch.setattr("internship_forms.services.UrllibClient", lambda timeout: client)

    def test_invalid_url_returns_field_error_for_popup(self, student_client, completed_document):
        response = student_client.put(self.URL.format(completed_document.pk), {"form_url": "https://example.com"}, format="json")
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert "Geçerli bir Google Form adresi değil" in response.data["errors"]["form_url"][0]

    def test_valid_url_is_saved_and_sent_on_completion(self, monkeypatch, student_client, admin_client, completed_document):
        client = FakeClient(form_html(FULL_FORM))
        self._use_fake(monkeypatch, client)

        response = student_client.put(self.URL.format(completed_document.pk), {"form_url": VIEW_URL}, format="json")
        assert response.status_code == status.HTTP_200_OK, response.data
        assert response.data["google_form"]["status"] == SubmissionStatus.WAITING

        response = admin_client.post(f"/api/documents/{completed_document.pk}/complete/")

        assert response.data["status"] == DocumentStatus.COMPLETED
        assert response.data["google_form"]["status"] == SubmissionStatus.SENT
        assert len(client.posted) == 1

    def test_student_cannot_change_completed_document_form(self, monkeypatch, student_client, completed_document):
        Document.objects.filter(pk=completed_document.pk).update(status=DocumentStatus.COMPLETED)
        self._use_fake(monkeypatch, FakeClient(form_html(FULL_FORM)))
        response = student_client.put(self.URL.format(completed_document.pk), {"form_url": VIEW_URL}, format="json")
        assert response.status_code == status.HTTP_403_FORBIDDEN

    def test_admin_can_resubmit(self, monkeypatch, admin_client, completed_document):
        client = FakeClient(form_html(FULL_FORM))
        self._use_fake(monkeypatch, client)
        GoogleFormSubmission.objects.create(document=completed_document, form_url=VIEW_URL, status=SubmissionStatus.FAILED)
        Document.objects.filter(pk=completed_document.pk).update(status=DocumentStatus.COMPLETED)

        response = admin_client.post(f"/api/documents/{completed_document.pk}/google-form/submit/")

        assert response.data["google_form"]["status"] == SubmissionStatus.SENT
        assert GoogleFormSubmission.objects.get().attempts == 1


@pytest.mark.django_db
class TestDeliveryHistory:
    def test_each_successful_send_is_kept(self, completed_document):
        from internship_forms.models import GoogleFormDelivery

        service = FormSubmissionService(GoogleFormsGateway(FakeClient(form_html(FULL_FORM))))
        submission = service.submit(service.attach(completed_document, VIEW_URL))
        service.submit(submission)  # yönetici yeniden gönderdi

        deliveries = list(GoogleFormDelivery.objects.all())
        assert len(deliveries) == 2
        assert deliveries[0].answers["Staj Yeri Adı"] == "Örnek Yazılım A.Ş."
        assert deliveries[0].form_title == "Staj Evrakı Teslim Formu"

    def test_history_survives_a_new_form_address(self, completed_document):
        """Öğrenci adresi değiştirince güncel kayıt sıfırlanır, forma ulaşmış yanıt silinmez."""
        from internship_forms.models import GoogleFormDelivery

        service = FormSubmissionService(GoogleFormsGateway(FakeClient(form_html(FULL_FORM))))
        service.submit(service.attach(completed_document, VIEW_URL))
        submission = service.attach(completed_document, VIEW_URL)

        assert submission.sent_answers == {} and submission.status == SubmissionStatus.WAITING
        assert GoogleFormDelivery.objects.count() == 1

    def test_failed_send_is_not_a_delivery(self, completed_document):
        from internship_forms.models import GoogleFormDelivery

        service = FormSubmissionService(GoogleFormsGateway(FakeClient(form_html(FULL_FORM))))
        submission = service.attach(completed_document, VIEW_URL)
        service._gateway = GoogleFormsGateway(FakeClient(status_code=404))
        service.submit(submission)
        assert not GoogleFormDelivery.objects.exists()
