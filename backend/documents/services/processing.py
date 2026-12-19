"""Uzun süren işlerin (OCR ile denetim, Google Form gönderimi) nerede çalışacağı.

`InlineDispatcher` işi isteğin içinde hemen çalıştırır (testler, hata ayıklama).
`BackgroundDispatcher` işi veritabanı işlemi tamamlandıktan sonra tek iş parçacıklı bir
kuyruğa (ThreadPoolExecutor) koyar; istek beklemeden döner. Tek işçi kullanılır çünkü TrOCR
modeli bellekte tek kopyadır ve aynı anda birden fazla belgeyi işlemek makineyi kilitler.

Servisler hangi sınıfla çalıştığını bilmez; yalnızca `dispatch()` çağırır (çok biçimlilik).
"""
import logging
from abc import ABC, abstractmethod
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

from django.conf import settings
from django.db import close_old_connections, transaction

logger = logging.getLogger(__name__)

Job = Callable[[int], object]


class Dispatcher(ABC):
    @abstractmethod
    def dispatch(self, job: Job, object_id: int) -> None:
        """`job(object_id)` çağrısını uygun zamanda ve yerde çalıştırır."""


class InlineDispatcher(Dispatcher):
    def dispatch(self, job: Job, object_id: int) -> None:
        job(object_id)


class BackgroundDispatcher(Dispatcher):
    _executor: ThreadPoolExecutor | None = None

    @classmethod
    def _pool(cls) -> ThreadPoolExecutor:
        if cls._executor is None:
            cls._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="belge-isci")
        return cls._executor

    def dispatch(self, job: Job, object_id: int) -> None:
        # Kayıt veritabanına yazılmadan işçi başlarsa belgeyi bulamaz; bu yüzden commit beklenir.
        transaction.on_commit(lambda: self._pool().submit(self._run, job, object_id))

    @staticmethod
    def _run(job: Job, object_id: int) -> None:
        close_old_connections()
        try:
            job(object_id)
        except Exception:  # işçi ölmesin; hata kayda geçsin
            logger.exception("Arka plan işi başarısız oldu (#%s)", object_id)
        finally:
            close_old_connections()


def get_dispatcher() -> Dispatcher:
    return BackgroundDispatcher() if settings.DOCUMENT_PROCESSING == "background" else InlineDispatcher()
