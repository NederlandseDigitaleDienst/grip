"""What can go wrong between Grip and RegelHet. The texts are technical, so never show them to a user."""


class RegelHetError(Exception):
    """RegelHet did not do what was asked."""


class RefusedError(RegelHetError):
    """The regulation or RegelHet refuses this fact. Nothing was recorded, and trying again does not help.

    The rule is the check of the regulation that failed, such as claim_is_nieuw, when RegelHet named one.
    """

    def __init__(self, reason: str, rule: str | None = None) -> None:
        super().__init__(reason)
        self.rule = rule


class BusyError(RegelHetError):
    """Others kept recording at the same time. Nothing was recorded, and trying again with the same key can help."""


class OccupiedError(RegelHetError):
    """Others kept RegelHet computing, so this question was not asked."""


class KeyReusedError(RegelHetError):
    """This key belongs to another fact, or to a fact of someone else. Nothing was recorded now."""


class UnavailableError(RegelHetError):
    """RegelHet gave no answer. A fact may have been recorded, so send it again with the same key."""


class UnexpectedAnswerError(RegelHetError):
    """RegelHet answered something that Grip cannot trust.

    With a recorded fact in it, that fact was recorded for certain. Without one, it is not known.
    """

    def __init__(self, reason: str, recorded: str | None = None) -> None:
        super().__init__(reason if recorded is None else f"{reason}, recorded as {recorded}")
        self.recorded = recorded
