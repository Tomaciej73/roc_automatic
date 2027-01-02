from rocbot.models import Receipt, Snapshot


class Pause(Exception):
    """W dzienniku wolno zapisać wyłącznie zdefiniowane w kodzie przyczyny."""


class ProtocolError(Pause):
    pass


class Declined(Pause):
    """Serwer odmówił wykonania zlecenia. Wynik jest znany i nie wymaga uzgodnienia."""


class SessionExpired(Pause):
    """Potrzebne ponowne logowanie. Zlecenie wysłane w tej sesji nie zostało wykonane."""

    recoverable = frozenset({"session_expired", "session_taken", "new_version"})


class Temporary(Exception):
    """Błąd przejściowy. refused oznacza, że zlecenie na pewno nie zostało wykonane."""

    def __init__(self, delay=0, *, refused=False):
        self.delay = delay
        self.refused = refused


class Unexplained(Temporary):
    """Serwer odpowiedział odmową bez przyczyny. Wynik widać już w następnym odczycie."""


def snapshot(data, account):
    state = Snapshot.model_validate(data)
    if state.city != account.city:
        raise ProtocolError("city_mismatch")
    return state


def receipt(data, offer):
    value = Receipt.model_validate(data)
    if value.operation != offer.operation or value.request_id != offer.request_id:
        raise ProtocolError("receipt_mismatch")
    return value
