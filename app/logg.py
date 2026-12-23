"""Håller hemligheter borta från loggen."""

import logging
import re

# Kalenderlänken öppnar kalendern utan inloggning, så nyckeln i den får inte stå i loggen.
CALENDAR = re.compile(r"(/kalender/)[^\s?]+")


class HideCalendar(logging.Filter):
    def filter(self, record):
        if isinstance(record.args, tuple):
            record.args = tuple(CALENDAR.sub(r"\1…", arg) if isinstance(arg, str) else arg for arg in record.args)
        return True


HIDE = HideCalendar()


def protect():
    logging.getLogger("uvicorn.access").addFilter(HIDE)
