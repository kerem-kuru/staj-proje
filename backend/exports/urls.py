from django.urls import path

from .views import Ek17ExportView

urlpatterns = [path("ek17/", Ek17ExportView.as_view(), name="ek17-export")]
