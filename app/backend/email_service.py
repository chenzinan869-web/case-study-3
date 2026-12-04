import os
import smtplib
import logging
from email.message import EmailMessage

logger = logging.getLogger("innovatech.email")

SMTP_HOST = os.getenv("SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASS = os.getenv("SMTP_PASS", "")
EMAIL_ENABLED = os.getenv("EMAIL_ENABLED", "false").lower() == "true"
SMTP_NOTIFY_TO = os.getenv("SMTP_NOTIFY_TO", "").strip()


def send_lifecycle_email(recipient: str, full_name: str, department: str, action: str) -> dict:
    """Sends an automated onboarding or offboarding notification email via STARTTLS SMTP."""
    recipient = SMTP_NOTIFY_TO or recipient
    if not recipient:
        return {"status": "skipped", "reason": "no recipient email provided"}
    subject = (
        f"[Innovatech HR] Welcome to {department} — Your Workstation is Provisioning"
        if action == "onboard"
        else f"[Innovatech HR] Offboarding Confirmation — Access & Workstation Decommissioned"
    )

    username = full_name.strip().split()[0].lower()
    tools = (
        "Docker, Git, Python3-venv, jq"
        if department.lower() == "engineering"
        else "GnuCash, LibreOffice Calc, curl"
    )

    if action == "onboard":
        body = (
            f"Hello {full_name},\n\n"
            f"Your onboarding request has been approved by HR.\n\n"
            f"Account & Workstation Summary:\n"
            f"- Department: {department}\n"
            f"- Entra ID RBAC Role: Employee.{department}\n"
            f"- Linux Workstation: vm-emp-{username} (Private VNet 10.20.1.0/24, no public IP)\n"
            f"- Linux Username: {username} (SSH key authentication only; CIS Level 1 hardened)\n"
            f"- Pre-installed Software: {tools}\n\n"
            f"You can sign in to the HR Self-Service Portal at https://hr.innovatech.local using your Microsoft Entra ID account.\n\n"
            f"Regards,\nInnovatech IT & HR Automation"
        )
    else:
        body = (
            f"Hello {full_name},\n\n"
            f"Your offboarding has been processed.\n\n"
            f"Security & Infrastructure Actions Completed:\n"
            f"- Entra ID RBAC role revoked\n"
            f"- Workstation vm-emp-{username} scheduled for automated Terraform destruction\n\n"
            f"Regards,\nInnovatech IT & HR Automation"
        )

    if not EMAIL_ENABLED or not SMTP_USER or not SMTP_PASS:
        logger.info(
            '{"event": "email_simulated", "action": "%s", "to": "%s", "subject": "%s"}',
            action,
            recipient,
            subject,
        )
        return {"status": "simulated", "to": recipient, "subject": subject}

    msg = EmailMessage()
    msg["From"] = f"Innovatech HR <{SMTP_USER}>"
    msg["To"] = recipient
    msg["Subject"] = subject
    msg.set_content(body)

    try:
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=10) as server:
            server.ehlo()
            server.starttls()
            server.login(SMTP_USER, SMTP_PASS)
            server.send_message(msg)
        logger.info('{"event": "email_sent", "action": "%s", "to": "%s"}', action, recipient)
        return {"status": "sent", "to": recipient}
    except Exception as exc:
        logger.error('{"event": "email_failed", "to": "%s", "error": "%s"}', recipient, str(exc))
        return {"status": "failed", "error": str(exc)}