from decimal import Decimal
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # "live" usa la API real de pey. "mock" es solo para desarrollo local:
    # simula pey en memoria y habilita el botón "Simular pago".
    pey_mode: str = "mock"
    pey_api_key: str = ""
    pey_webhook_secret: str = ""
    pey_base_url: str = "https://api.pey.mx"
    pey_bank_account_id: str = ""

    # Datos del negocio que usa esta instalación de Trama
    negocio_nombre: str = "Taller Roble y Nogal"
    negocio_token: str = ""  # contraseña del panel del negocio

    # Tope por cobro: algunos bancos limitan cada operación CoDi (p. ej. $8,000).
    # Una etapa mayor se cobra en varias partes.
    limite_cobro_mxn: Decimal = Decimal("8000.00")
    cobro_expiracion_seg: int = 600  # pey pide mínimo 360

    # Demo para el jurado: crea pedidos de muestra donde cada cobro es de precio_demo_mxn.
    # Solo con el código correcto; vacío = desactivado.
    codigo_jurado: str = ""
    codigo_jurado_max_usos: int = 30
    precio_demo_mxn: Decimal = Decimal("1.00")

    database_url: str = "sqlite:///./trama.db"
    # Clave Fernet para cifrar las CLABE de devolución
    fernet_key: str = ""
    clabe_ttl_dias: int = 30

    # Para el estimado de "comisión evitada" (ajústalo a un proveedor real)
    tarjeta_comision_pct: Decimal = Decimal("3.5")
    tarjeta_comision_fija: Decimal = Decimal("2.50")
    tarjeta_iva: bool = True

    max_xml_kb: int = 1024
    frontend_dist: Path = Path(__file__).resolve().parent.parent.parent / "frontend" / "dist"

    @property
    def es_mock(self) -> bool:
        return self.pey_mode != "live"

    @property
    def demo_activa(self) -> bool:
        return bool(self.codigo_jurado) and self.precio_demo_mxn > 0


@lru_cache
def get_settings() -> Settings:
    return Settings()
