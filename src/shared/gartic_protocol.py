"""The wire format only carries a Gartic room id. Never accept a remote URL."""
import re
from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices

_GARTIC_CLOSE = "ORACLE_GARTIC_CLOSE"
_GARTIC_STATUS = "ORACLE_GARTIC_STATUS"
_GARTIC_OPEN = "ORACLE_GARTIC_OPEN"
_GARTIC_JOIN = "ORACLE_GARTIC_JOIN"
_GARTIC_HOME = "https://garticphone.com/ru"
_GARTIC_CODE = re.compile(r"[a-zA-Z0-9_-]{5,64}", re.ASCII)
_GARTIC_INVITE = re.compile(
    r"(?i:https://(?:www\.)?garticphone\.com)/(?:[a-zA-Z]{2}(?:-[a-zA-Z]{2})?/?|)\?c=([a-zA-Z0-9_-]{5,64})",
    re.ASCII,
)


def _gartic_parse(text):
    if not isinstance(text, str) or len(text) > 256:
        return None
    hit = re.fullmatch(r"(?i:https://(?:www\.)?garticphone\.com)/(?:[a-zA-Z]{2}(?:-[a-zA-Z]{2})?/)?([a-zA-Z0-9]{8})/?", text.strip(), re.ASCII)
    if not hit:
        hit = _GARTIC_INVITE.fullmatch(text.strip())
    return hit.group(1) if hit else None


def _gartic_launch(url):
    return QDesktopServices.openUrl(QUrl(url))
