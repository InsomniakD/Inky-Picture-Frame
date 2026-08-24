#!/usr/bin/env python3
"""Shared helpers for the scripts that mail commands to the frame.

The frame polls a Gmail mailbox and reacts to the *subject* of each message it
finds. Every command carries a password protected ZIP archive as its attachment,
and the frame recognises the archive by file name, so the names in
``ARCHIVE_NAMES`` must stay in step with the globs in ``Inkymain/Check_mail.py``.
"""

import glob
import os
import smtplib
import ssl
import sys
import time
from email import encoders
from email.mime.base import MIMEBase
from email.mime.multipart import MIMEMultipart
from pathlib import Path

import pyminizip

from messages import t

SMTP_SERVER = "smtp.gmail.com"
SMTP_PORT = 587  # STARTTLS

# Subject -> archive file name. Inkymain/Check_mail.py globs for these exact
# names; changing one here means changing it there too.
ARCHIVE_NAMES = {
    "Image_add": "Image_add.zip",
    "Remove_PIC": "Image_to_del.zip",
    "Delete_&_add": "Image_add.zip",
    "Program_Update": "Prog_Update.zip",
}


def credentials_path(curpath):
    """Return the path of the credentials file next to the calling script."""
    return Path(curpath) / "Fichiers_annexes" / "ID" / "maillogin.pwd"


def load_credentials(curpath):
    """Read maillogin.pwd and return (address, app_password, archive_password).

    Exits with a readable message when the file is missing, which is the usual
    first-run mistake: only ``maillogin.pwd.example`` ships with the repository.
    """
    path = credentials_path(curpath)
    if not path.is_file():
        print(t("missing_credentials", path=path))
        time.sleep(10)
        sys.exit(1)
    with open(path, "r", encoding="utf-8") as handle:
        lines = [line.rstrip("\n").strip() for line in handle if line.strip()]
    if len(lines) < 3:
        print(t("missing_credentials", path=path))
        time.sleep(10)
        sys.exit(1)
    return lines[0], lines[1], lines[2]


def zip_folder(curpath):
    """Return the staging folder the archives are written to."""
    folder = Path(curpath) / "Fichiers_annexes" / "zip_envoie_mail"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def build_archive(pictures, destination, archive_password):
    """Compress ``pictures`` into ``destination``, protected by a password."""
    print(t("archive_building"))
    pyminizip.compress_multiple([str(p) for p in pictures], [],
                                str(destination), archive_password, 1)

    # pyminizip writes asynchronously on some builds; wait for the file to land.
    for _ in range(20):
        if os.path.exists(destination):
            return True
        time.sleep(0.5)
    return os.path.exists(destination)


def send_archive(subject, archive, address, app_password):
    """Mail ``archive`` to the frame's own mailbox under ``subject``.

    Returns True when the message was handed to Gmail, False on any failure.
    """
    message = MIMEMultipart()
    message["From"] = address
    message["To"] = address
    message["Subject"] = subject

    with open(archive, "rb") as attachment:
        payload = MIMEBase("application", "octet-stream")
        payload.set_payload(attachment.read())
    encoders.encode_base64(payload)
    payload.add_header("Content-Disposition", "attachment",
                       filename=Path(archive).name)
    message.attach(payload)

    # Use the system trust store rather than a checked-in CA bundle, so the
    # frame keeps working as Google rotates its certificates.
    context = ssl.create_default_context()
    server = None
    try:
        server = smtplib.SMTP(SMTP_SERVER, SMTP_PORT, timeout=30)
        server.starttls(context=context)
        server.ehlo()
        server.login(address, app_password)
        server.sendmail(address, address, message.as_string())
    except Exception as error:          # noqa: BLE001 - shown to a non-technical user
        print(error)
        print(t("auth_error"))
        return False
    finally:
        if server is not None:
            try:
                server.quit()
            except smtplib.SMTPException:
                pass
    print(t("archive_sent"))
    return True


def countdown_delete(archive, seconds=5):
    """Delete the local archive after a visible countdown the user can abort."""
    if not os.path.exists(archive):
        return
    print(t("deleting_countdown"))
    for remaining in range(seconds, 0, -1):
        print(f"    {remaining}")
        time.sleep(1)
    os.remove(archive)
    print(t("archive_deleted"))


def clear_staging(curpath):
    """Remove any archive left over from an interrupted run."""
    for stale in glob.glob(str(zip_folder(curpath) / "*.zip")):
        os.remove(stale)
