import logging

# FeeLink's own log lines (worker job results; in local dev, the WhatsApp messages and parents'
# sign-in codes that aren't really sent) go to stderr. Uvicorn and arq only set up their own.
_log = logging.getLogger("feeapp")
if not _log.handlers:
    _handler = logging.StreamHandler()
    _handler.setFormatter(logging.Formatter("%(levelname)s:     %(name)s: %(message)s"))
    _log.addHandler(_handler)
    _log.setLevel(logging.INFO)
