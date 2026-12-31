from rocbot.models import Receipt, Snapshot


class Pause(Exception):
    """W dzienniku wolno zapisać wyłącznie zdefiniowane w kodzie przyczyny."""


class ProtocolError(Pause):
    pass


class SessionExpired(Pause):
    recoverable = frozenset({"session_expired", "session_taken"})


class Temporary(Exception):
    def __init__(self, delay=0):
        self.delay = delay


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
