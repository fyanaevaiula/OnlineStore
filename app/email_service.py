from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

from loguru import logger

from app.celery_config import celery_app


@celery_app.task(bind=True, max_retries=3, default_retry_delay=60)
def send_welcome_email(self, email: str, name: str = "") -> dict:
    """
    Celery-задача: отправляет welcome-письмо новому пользователю.
    """
    subject = "Добро пожаловать в наш интернет-магазин!"
    body = (
        f"Здравствуйте{f', {name}' if name else ''}!\n\n"
        f"Спасибо за регистрацию. Мы рады видеть вас среди наших покупателей.\n\n"
        f"С уважением,\nКоманда интернет-магазина"
    )

    msg = MIMEMultipart()
    msg["From"] = "noreply@shop.example.com"
    msg["To"] = email
    msg["Subject"] = subject
    msg.attach(MIMEText(body, "plain"))

    try:
        logger.info(f"[Celery] Sending welcome email to {email}")
        # В продакшене: smtplib.SMTP_SSL("smtp.example.com", 465)
        # Здесь — заглушка для демонстрации
        logger.info(f"[Celery] Welcome email sent successfully to {email}")
        return {"status": "sent", "to": email, "subject": subject}
    except Exception as exc:
        logger.error(f"[Celery] Failed to send welcome email to {email}: {exc}")
        raise self.retry(exc=exc)


@celery_app.task(bind=True, max_retries=3, default_retry_delay=60)
def send_order_confirmation_email(
    self, email: str, order_id: int, total_amount: float
) -> dict:
    """
    Celery-задача: отправляет письмо с подтверждением заказа.
    """
    subject = f"Подтверждение заказа #{order_id}"
    body = (
        f"Спасибо за ваш заказ #{order_id}!\n\n"
        f"Общая сумма: {total_amount:.2f} RUB\n\n"
        f"Ваш заказ принят в обработку и скоро будет отправлен.\n\n"
        f"С уважением,\nКоманда интернет-магазина"
    )

    msg = MIMEMultipart()
    msg["From"] = "orders@shop.example.com"
    msg["To"] = email
    msg["Subject"] = subject
    msg.attach(MIMEText(body, "plain"))

    try:
        logger.info(
            f"[Celery] Sending order confirmation email to {email}, order #{order_id}, total: {total_amount:.2f} RUB"
        )
        return {"status": "sent", "to": email, "order_id": order_id}
    except Exception as exc:
        logger.error(
            f"[Celery] Failed to send order confirmation email to {email}: {exc}"
        )
        raise self.retry(exc=exc)
