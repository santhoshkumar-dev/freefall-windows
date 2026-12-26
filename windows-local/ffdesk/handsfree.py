"""The captions of the desk, by the name under which everybody knows them: `desk.handsfree.panel`."""

from .caption import Caption


class Session:
    def __init__(self, desk):
        self.panel = Caption(desk)
