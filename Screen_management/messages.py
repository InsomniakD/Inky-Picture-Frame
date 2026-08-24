#!/usr/bin/env python3
"""User-facing strings for the Screen_management scripts, in English and French.

Pick a language by either:

  * setting the ``INKY_LANG`` environment variable to ``en`` or ``fr``, or
  * editing ``DEFAULT_LANG`` just below.

The environment variable wins when both are set. Any unknown value falls back to
English. To add a language, add its code to every entry of ``MESSAGES``.
"""

import os

# Change this to "fr" to run the scripts in French.
DEFAULT_LANG = "en"

SUPPORTED_LANGS = ("en", "fr")

MESSAGES = {
    # --- shared -----------------------------------------------------------
    "yes_words": {
        "en": ("yes", "y", "ok"),
        "fr": ("oui", "o", "ok"),
    },
    "ok_words": {
        "en": ("ok", "okay"),
        "fr": ("ok",),
    },
    "wrong_answer": {
        "en": "Unrecognised answer - closing.",
        "fr": "Mauvaise réponse - fermeture du programme.",
    },
    "press_enter_quit": {
        "en": "\nPress Enter to close this window.",
        "fr": "\nAppuie sur Entrée pour quitter le programme.",
    },
    "archive_building": {
        "en": "Building the archive...",
        "fr": "Archive en cours de création...",
    },
    "archive_ready": {
        "en": "The archive is ready to be sent to the frame.",
        "fr": "L'archive est prête à être envoyée vers le cadre.",
    },
    "archive_missing": {
        "en": "Something went wrong - the archive was not created.",
        "fr": "Oups, il y a un souci : l'archive n'a pas été créée.",
    },
    "archive_sent": {
        "en": "Archive sent.",
        "fr": "Archive envoyée.",
    },
    "archive_deleted": {
        "en": "Archive deleted.",
        "fr": "Archive supprimée.",
    },
    "deleting_countdown": {
        "en": "Deleting the local archive in (Ctrl+C to cancel)",
        "fr": "Suppression de l'archive locale dans (Ctrl+C pour annuler)",
    },
    "auth_error": {
        "en": ("\nMail authentication failed. Check the address and the app "
               "password in Fichiers_annexes/ID/maillogin.pwd."),
        "fr": ("\nÉchec de l'authentification mail. Vérifie l'adresse et le mot "
               "de passe d'application dans Fichiers_annexes/ID/maillogin.pwd."),
    },
    "missing_credentials": {
        "en": ("Credentials file not found: {path}\n"
               "Copy maillogin.pwd.example to maillogin.pwd and fill it in."),
        "fr": ("Fichier d'identifiants introuvable : {path}\n"
               "Copie maillogin.pwd.example vers maillogin.pwd et remplis-le."),
    },

    # --- 1 - resize -------------------------------------------------------
    "resize_intro": {
        "en": ("Copy the pictures you want to send into the 'Image_original' "
               "folder.\nThey will be resized to fit the frame."),
        "fr": ("Copie les images que tu souhaites envoyer dans le dossier "
               "'Image_original'.\nElles seront redimensionnées pour être "
               "compatibles avec le cadre."),
    },
    "resize_ask_open": {
        "en": "\nOpen that folder automatically? (yes/no): ",
        "fr": "\nVeux-tu que le dossier s'ouvre automatiquement ? (oui/non) : ",
    },
    "resize_ask_done": {
        "en": "\nType 'ok' once the pictures are in place: ",
        "fr": "\nQuand tu les as déposées, écris 'ok' : ",
    },
    "resize_no_images": {
        "en": ("There are no pictures in 'Image_original'. Run the script "
               "again once you have copied some in."),
        "fr": ("Il n'y a pas d'image dans le dossier 'Image_original'. Relance "
               "le script après en avoir déposé."),
    },
    "resize_total_one": {
        "en": "\n\n1 picture was resized.",
        "fr": "\n\n1 image a été redimensionnée.",
    },
    "resize_total_many": {
        "en": "\n\n{count} pictures were resized.",
        "fr": "\n\n{count} images ont été redimensionnées.",
    },
    "resize_rotated_one": {
        "en": "One was also rotated: {names}",
        "fr": "Une a également subi une rotation : {names}",
    },
    "resize_rotated_many": {
        "en": "{count} were also rotated:\n{names}",
        "fr": "{count} images ont subi une rotation :\n{names}",
    },
    "resize_check": {
        "en": ("\nCheck the result in 'Image_a_envoyer'. That folder will open "
               "in a few seconds.\n"),
        "fr": ("\nTu peux vérifier le résultat dans 'Image_a_envoyer'. Le "
               "dossier s'ouvre dans quelques secondes.\n"),
    },
    "resize_next_step": {
        "en": ("If the pictures look right you can send them with "
               "'2 - Envoyer_les_images.py'.\nOtherwise resize them yourself "
               "and drop them straight into 'Image_a_envoyer'.\n"),
        "fr": ("Si les images te conviennent, tu peux les envoyer avec "
               "'2 - Envoyer_les_images.py'.\nSinon redimensionne-les toi-même "
               "et dépose-les dans 'Image_a_envoyer'.\n"),
    },
    "resize_ask_open_sender": {
        "en": "Open the sending script now? (yes/no, Enter to just quit): ",
        "fr": ("Ouvrir le script d'envoi maintenant ? (oui/non, Entrée pour "
               "quitter) : "),
    },

    # --- 2 - send ---------------------------------------------------------
    "send_intro": {
        "en": ("The pictures to send should already be in 'Image_a_envoyer' if "
               "you ran the resize script.\n\nYou can also drop pictures in "
               "yourself, but they must be exactly 600x448 pixels.\n\nType 'ok' "
               "when you are ready: "),
        "fr": ("Si tu as lancé le script de redimensionnement, les images à "
               "envoyer sont dans 'Image_a_envoyer'.\n\nTu peux aussi en "
               "déposer toi-même, mais elles doivent faire exactement 600x448 "
               "pixels.\n\nÉcris 'ok' quand c'est bon pour toi : "),
    },
    "send_ok": {
        "en": "Great.",
        "fr": "Super !",
    },
    "send_no_images": {
        "en": "\nThere are no pictures in 'Image_a_envoyer'.",
        "fr": "\nIl n'y a pas d'image dans le dossier 'Image_a_envoyer'.",
    },
    "send_confirm": {
        "en": "Send it? (yes/no): ",
        "fr": "On l'envoie ? (oui/non) : ",
    },
    "send_sending": {
        "en": "\nSending...",
        "fr": "\nEnvoi en cours...",
    },
    "send_cancelled": {
        "en": "Cancelled.",
        "fr": "Annulation.",
    },

    # --- delete -----------------------------------------------------------
    "del_intro": {
        "en": ("Copy the pictures you want to delete from 'Toutes_les_images' "
               "into 'Image_a_supprimer'."),
        "fr": ("Copie les images que tu souhaites supprimer depuis "
               "'Toutes_les_images' vers 'Image_a_supprimer'."),
    },
    "del_ask_open": {
        "en": "\nOpen both folders automatically? (yes/no): ",
        "fr": "\nVeux-tu ouvrir automatiquement les deux dossiers ? (oui/non) : ",
    },
    "del_ask_done": {
        "en": "\nType 'ok' once the pictures to delete are in place: ",
        "fr": "\nQuand tu as déposé les images à supprimer, écris 'ok' : ",
    },
    "del_no_images": {
        "en": ("There are no pictures in 'Image_a_supprimer'. Run the script "
               "again once you have copied some in."),
        "fr": ("Il n'y a pas d'image dans le dossier 'Image_a_supprimer'. "
               "Relance le script après en avoir déposé."),
    },
    "del_building": {
        "en": "Building the deletion archive...",
        "fr": "Archive de suppression en cours de création...",
    },
    "del_ready": {
        "en": "The deletion archive is ready to be sent to the frame.",
        "fr": "L'archive de suppression est prête à être envoyée vers le cadre.",
    },
    "del_confirm": {
        "en": "Are you sure you want to delete them? (yes/no): ",
        "fr": "Tu es sûr de vouloir les supprimer ? (oui/non) : ",
    },
    "del_going": {
        "en": "\nGoing ahead.",
        "fr": "\nAllons-y alors.",
    },
    "del_cancelled": {
        "en": "Cancelled - nothing will be deleted.",
        "fr": "Annulation - rien ne sera supprimé.",
    },
    "del_sent": {
        "en": "Deletion archive sent.",
        "fr": "Archive de suppression envoyée.",
    },
    "del_done": {
        "en": "\nThe pictures will be removed the next time the frame starts up.",
        "fr": "\nLes images seront supprimées au prochain démarrage du cadre.",
    },

    # --- replace-all ------------------------------------------------------
    "replace_warning": {
        "en": ("WARNING: this replaces EVERY picture on the frame with the "
               "contents of 'Image_a_envoyer'.\nEverything currently on the "
               "frame will be erased."),
        "fr": ("ATTENTION : ceci remplace TOUTES les images du cadre par le "
               "contenu de 'Image_a_envoyer'.\nTout ce qui est actuellement sur "
               "le cadre sera effacé."),
    },
}


def _lang():
    lang = os.environ.get("INKY_LANG", DEFAULT_LANG).lower()
    return lang if lang in SUPPORTED_LANGS else "en"


LANG = _lang()


def t(key, **kwargs):
    """Return message ``key`` in the active language, formatted with kwargs."""
    entry = MESSAGES[key]
    text = entry.get(LANG, entry["en"])
    return text.format(**kwargs) if kwargs else text


def is_yes(answer):
    """True when the user typed an affirmative, in either supported language."""
    answer = answer.strip().strip("'\"").lower()
    return answer in MESSAGES["yes_words"]["en"] + MESSAGES["yes_words"]["fr"]


def is_ok(answer):
    """True when the user typed the 'ok' confirmation, in either language."""
    answer = answer.strip().strip("'\"").lower()
    return answer in MESSAGES["ok_words"]["en"] + MESSAGES["ok_words"]["fr"]
