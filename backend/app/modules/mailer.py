"""SMTP delivery for password recovery
no token is logged."""
import os
import smtplib
from email.message import EmailMessage


def send_password_reset_email(recipient: str, token: str) -> None:
    host = os.getenv("SMTP_HOST")
    sender = os.getenv("SMTP_FROM")
    if not host or not sender:
        raise RuntimeError("smtp_not_configured")
    port = int(os.getenv("SMTP_PORT", "587"))
    username = os.getenv("SMTP_USERNAME")
    password = os.getenv("SMTP_PASSWORD")
    frontend = os.getenv("FRONTEND_BASE_URL", "http://localhost:5173").rstrip("/")
    link = frontend + "/reset-password?token=" + token
    message = EmailMessage()
    message["Subject"] = "Recuperação de senha — GC Intelligence"
    message["From"] = sender
    message["To"] = recipient
    message.set_content(
        "Recebemos uma solicitação de recuperação de senha. "
        "Acesse o link abaixo para cadastrar uma nova senha. "
        "Se você não solicitou, ignore esta mensagem.\n\n" + link
    )
    if port == 465:
        with smtplib.SMTP_SSL(host, port, timeout=10) as smtp:
            if username:
                smtp.login(username, password or "")
            smtp.send_message(message)
    else:
        with smtplib.SMTP(host, port, timeout=10) as smtp:
            smtp.starttls()
            if username:
                smtp.login(username, password or "")
            smtp.send_message(message)
