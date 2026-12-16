from typing import Annotated

from fastapi import Depends

from src.core.ports import MailerPort
from src.core.settings import settings
from src.services.mailer.client import ResendMailerService


def get_mailer_service() -> MailerPort:
    return ResendMailerService(
        api_key=settings.RESEND_API_KEY, resend_domain=settings.RESEND_DOMAIN
    )


MailerServiceDep = Annotated[MailerPort, Depends(get_mailer_service)]
