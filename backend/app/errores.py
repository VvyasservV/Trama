"""Errores que se le pueden mostrar al usuario, con su código HTTP."""


class TramaError(Exception):
    status = 400


class ClaveIncorrecta(TramaError):
    status = 403


class NoAplica(TramaError):
    status = 409


class NoDisponible(TramaError):
    status = 503


class LimiteError(TramaError):
    status = 429

    def __init__(self, mensaje: str, reintentar_en: int):
        super().__init__(mensaje)
        self.reintentar_en = reintentar_en
