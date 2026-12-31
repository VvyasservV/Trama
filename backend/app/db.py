"""Modelos de base de datos (SQLite en local, Postgres en producción)."""
from __future__ import annotations

import secrets
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import (
    JSON, Boolean, DateTime, ForeignKey, Index, Integer, LargeBinary, Numeric, String, Text, UniqueConstraint, create_engine, false,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker
from sqlalchemy.types import TypeDecorator

CERO = Decimal("0")


def ahora() -> datetime:
    return datetime.now(timezone.utc)


class UTCDateTime(TypeDecorator):
    """Guarda fechas en UTC y siempre las regresa con zona horaria (SQLite las pierde)."""
    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is not None and value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value

    def process_result_value(self, value, dialect):
        if value is not None and value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value


class Base(DeclarativeBase):
    pass


class Negocio(Base):
    """Negocio registrado desde la página. El negocio principal (el de las variables de
    entorno) no vive aquí: sus pedidos tienen negocio_id vacío."""
    __tablename__ = "negocios"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    nombre: Mapped[str] = mapped_column(String(120))
    giro: Mapped[str] = mapped_column(String(60), default="")
    correo: Mapped[str] = mapped_column(String(254), unique=True, index=True)
    clave_hash: Mapped[str] = mapped_column(String(200))
    # Llave de pey y secreto del webhook, cifrados con FERNET_KEY
    pey_api_key_cifrada: Mapped[str] = mapped_column(Text, default="")
    webhook_secreto_cifrado: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Para comprobar que las facturas que sube son suyas. Vacío = todavía no lo guarda
    rfc: Mapped[str] = mapped_column(String(13), default="", server_default="")
    creado: Mapped[datetime] = mapped_column(UTCDateTime, default=ahora)


class Pedido(Base):
    __tablename__ = "pedidos"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    # Vacío = negocio principal
    negocio_id: Mapped[int | None] = mapped_column(ForeignKey("negocios.id"), nullable=True, index=True)
    # Token del enlace público del cliente (no adivinable)
    token: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    cliente: Mapped[str] = mapped_column(String(120))
    descripcion: Mapped[str] = mapped_column(Text)
    total: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    creado: Mapped[datetime] = mapped_column(UTCDateTime, default=ahora)
    cancelado: Mapped[bool] = mapped_column(Boolean, default=False)
    # Pedido de demostración: cada cobro es de precio_demo_mxn y se avisa en pantalla
    demo: Mapped[bool] = mapped_column(Boolean, default=False)
    etapas: Mapped[list["Etapa"]] = relationship(back_populates="pedido", order_by="Etapa.orden")
    avances: Mapped[list["Avance"]] = relationship(back_populates="pedido", order_by="Avance.id")
    factura: Mapped["Factura | None"] = relationship(back_populates="pedido", uselist=False)
    negocio: Mapped[Negocio | None] = relationship()

    @property
    def folio(self) -> str:
        return f"TR-{self.id:03d}"


class Etapa(Base):
    __tablename__ = "etapas"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    pedido_id: Mapped[int] = mapped_column(ForeignKey("pedidos.id"), index=True)
    orden: Mapped[int] = mapped_column(Integer)
    nombre: Mapped[str] = mapped_column(String(80))
    # Texto que ve el cliente cuando se paga esta etapa (p. ej. "En producción")
    al_pagar: Mapped[str] = mapped_column(String(80), default="")
    monto: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    pagado: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=CERO)
    # pendiente -> por_cobrar (el negocio la habilita) -> pagada
    estado: Mapped[str] = mapped_column(String(20), default="pendiente")
    habilitada: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    liquidada: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    pedido: Mapped[Pedido] = relationship(back_populates="etapas")
    cobros: Mapped[list["Cobro"]] = relationship(back_populates="etapa", order_by="Cobro.id")

    @property
    def restante(self) -> Decimal:
        return max(self.monto - self.pagado, CERO)


class Avance(Base):
    """Bitácora visible para el cliente: pagos recibidos y notas del negocio."""
    __tablename__ = "avances"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    pedido_id: Mapped[int] = mapped_column(ForeignKey("pedidos.id"), index=True)
    fecha: Mapped[datetime] = mapped_column(UTCDateTime, default=ahora)
    tipo: Mapped[str] = mapped_column(String(20))  # pago | nota | etapa | creado | devolucion
    texto: Mapped[str] = mapped_column(Text)
    pedido: Mapped[Pedido] = relationship(back_populates="avances")


class Factura(Base):
    """CFDI del pedido (normalmente PPD) para calcular los datos de cada complemento de pago."""
    __tablename__ = "facturas"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    pedido_id: Mapped[int] = mapped_column(ForeignKey("pedidos.id"), unique=True)
    uuid: Mapped[str] = mapped_column(String(36))
    serie_folio: Mapped[str] = mapped_column(String(60), default="")
    fecha: Mapped[str] = mapped_column(String(25))
    metodo_pago: Mapped[str] = mapped_column(String(3))
    moneda: Mapped[str] = mapped_column(String(3))
    total: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    emisor_rfc: Mapped[str] = mapped_column(String(13))
    receptor_rfc: Mapped[str] = mapped_column(String(13))
    receptor_nombre: Mapped[str] = mapped_column(String(255), default="")
    pedido: Mapped[Pedido] = relationship(back_populates="factura")


class Cobro(Base):
    """Estados:
    - creando: se guardó antes de pedirlo a pey; `expira` es el plazo para que conteste.
    - pendiente: el cliente ya lo puede pagar.
    - pagado
    - expirado, reemplazado, sin_respuesta: ya no se muestran, pero un pago tardío se registra igual.
    - fallido: pey lo rechazó y no existe.
    """
    __tablename__ = "cobros"
    __table_args__ = (
        Index("uq_cobro_vivo_por_etapa", "etapa_id", unique=True,
              postgresql_where=text("estado IN ('creando', 'pendiente')"),
              sqlite_where=text("estado IN ('creando', 'pendiente')")),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    etapa_id: Mapped[int] = mapped_column(ForeignKey("etapas.id"), index=True)
    metodo: Mapped[str] = mapped_column(String(10))  # qr | push
    # IDC del QR o transactionId del push. Vacío hasta que pey contesta
    pey_id: Mapped[str | None] = mapped_column(String(64), unique=True, index=True, nullable=True)
    # Identificador propio que viaja en metadata: permite reconocer el pago aunque la respuesta de pey se pierda
    referencia: Mapped[str | None] = mapped_column(String(32), unique=True, index=True, nullable=True)
    monto: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    estado: Mapped[str] = mapped_column(String(20), default="pendiente")
    creado: Mapped[datetime] = mapped_column(UTCDateTime, default=ahora)
    expira: Mapped[datetime] = mapped_column(UTCDateTime)
    pagado: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    qr_string: Mapped[str | None] = mapped_column(Text, nullable=True)
    qr_image: Mapped[str | None] = mapped_column(Text, nullable=True)
    num_ref: Mapped[str] = mapped_column(String(7))
    telefono_ultimos4: Mapped[str | None] = mapped_column(String(4), nullable=True)
    etapa: Mapped[Etapa] = relationship(back_populates="cobros")
    pagos: Mapped[list["Pago"]] = relationship(back_populates="cobro")

    @property
    def vigente(self) -> bool:
        return self.estado in ("creando", "pendiente") and self.expira > ahora()


class Pago(Base):
    """Cada transacción confirmada. transaction_id único = idempotencia."""
    __tablename__ = "pagos"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    transaction_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    cobro_id: Mapped[int] = mapped_column(ForeignKey("cobros.id"), index=True)
    monto: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    pagado: Mapped[datetime] = mapped_column(UTCDateTime)
    # Pago que no se aplica (cobro ya pagado, moneda o monto incorrectos): hay que devolverlo
    extra: Mapped[bool] = mapped_column(Boolean, default=False)
    excedente: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=CERO)
    motivo: Mapped[str | None] = mapped_column(String(120), nullable=True)
    devuelto: Mapped[bool] = mapped_column(Boolean, default=False)
    clabe_cifrada: Mapped[str | None] = mapped_column(Text, nullable=True)
    clabe_ultimos4: Mapped[str | None] = mapped_column(String(4), nullable=True)
    clave_rastreo: Mapped[str | None] = mapped_column(String(64), nullable=True)
    cobro: Mapped[Cobro] = relationship(back_populates="pagos")
    devoluciones: Mapped[list["Devolucion"]] = relationship(
        back_populates="pago", order_by="Devolucion.id", cascade="all, delete-orphan", lazy="selectin")

    @property
    def sobrante(self) -> Decimal:
        """Lo que no se aplicó a la etapa y hay que devolver."""
        return self.monto if self.extra else (self.excedente or CERO)

    @property
    def devuelto_total(self) -> Decimal:
        return sum((d.monto for d in self.devoluciones), CERO)

    @property
    def por_devolver(self) -> Decimal:
        return max(CERO, self.sobrante - self.devuelto_total)

    @property
    def devolvible(self) -> Decimal:
        return self.monto - self.devuelto_total

    @property
    def neto(self) -> Decimal:
        """Lo aplicado a la etapa que no se ha devuelto. Una devolución cubre primero lo que sobró."""
        if self.extra:
            return CERO
        return self.monto - self.sobrante - max(CERO, self.devuelto_total - self.sobrante)


class Devolucion(Base):
    """Dinero que el negocio regresó por su cuenta. Sin fecha = se marcó antes de que se guardara."""
    __tablename__ = "devoluciones"
    # Dos clics o dos pestañas no cuentan doble
    __table_args__ = (UniqueConstraint("pago_id", "clave_rastreo", name="uq_devolucion_por_clave"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    pago_id: Mapped[int] = mapped_column(ForeignKey("pagos.id"), index=True)
    monto: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    clave_rastreo: Mapped[str | None] = mapped_column(String(30), nullable=True)
    fecha: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    pago: Mapped[Pago] = relationship(back_populates="devoluciones")


class PagoSinAsignar(Base):
    """Pago que entró con la llave del negocio y no corresponde a ningún cobro de Trama."""
    __tablename__ = "pagos_sin_asignar"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    transaction_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    negocio_id: Mapped[int | None] = mapped_column(ForeignKey("negocios.id"), nullable=True, index=True)
    monto: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    moneda: Mapped[str] = mapped_column(String(8))
    pagado: Mapped[datetime] = mapped_column(UTCDateTime)
    concepto: Mapped[str] = mapped_column(String(120), default="")
    clabe_cifrada: Mapped[str | None] = mapped_column(Text, nullable=True)
    clabe_ultimos4: Mapped[str | None] = mapped_column(String(4), nullable=True)
    clave_rastreo: Mapped[str | None] = mapped_column(String(64), nullable=True)
    resuelto: Mapped[bool] = mapped_column(Boolean, default=False)
    avisado: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())


class CorridaConciliacion(Base):
    """Cada vez que se buscaron en pey los pagos de un negocio. negocio_id vacío = negocio principal."""
    __tablename__ = "corridas_conciliacion"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    negocio_id: Mapped[int | None] = mapped_column(ForeignKey("negocios.id"), nullable=True, index=True)
    fin: Mapped[datetime] = mapped_column(UTCDateTime, default=ahora)
    ok: Mapped[bool] = mapped_column(Boolean)
    encontrados: Mapped[int] = mapped_column(Integer, default=0)  # pagos que el webhook no trajo
    avisado: Mapped[bool] = mapped_column(Boolean, default=False)


class Sesion(Base):
    """Sesión del panel. negocio_id vacío = negocio principal."""
    __tablename__ = "sesiones"
    huella: Mapped[str] = mapped_column(String(64), primary_key=True)
    negocio_id: Mapped[int | None] = mapped_column(ForeignKey("negocios.id"), nullable=True, index=True)
    expira: Mapped[datetime] = mapped_column(UTCDateTime)


class Limite(Base):
    """Cuántas veces se hizo algo hasta `vence`. La clave no contiene el dato original."""
    __tablename__ = "limites"
    clave: Mapped[str] = mapped_column(String(100), primary_key=True)
    n: Mapped[int] = mapped_column(Integer)
    vence: Mapped[datetime] = mapped_column(UTCDateTime)


class Auditoria(Base):
    """Acciones delicadas del panel. negocio_id vacío = negocio principal."""
    __tablename__ = "auditoria"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    fecha: Mapped[datetime] = mapped_column(UTCDateTime, default=ahora)
    negocio_id: Mapped[int | None] = mapped_column(ForeignKey("negocios.id"), nullable=True, index=True)
    accion: Mapped[str] = mapped_column(String(40))
    objeto: Mapped[str] = mapped_column(String(80), default="")


class MarcaNegocio(Base):
    """El aspecto de la página de pago. dueno es el id del negocio; 0 = negocio principal, que no tiene fila."""
    __tablename__ = "marcas"
    dueno: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    datos: Mapped[dict] = mapped_column(JSON)


class Imagen(Base):
    """Logo, foto o fondo. Viven en la base porque el disco de Render se borra en cada despliegue."""
    __tablename__ = "imagenes"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=lambda: secrets.token_hex(16))
    dueno: Mapped[int] = mapped_column(Integer, index=True)
    tipo: Mapped[str] = mapped_column(String(20))
    datos: Mapped[bytes] = mapped_column(LargeBinary)
    creado: Mapped[datetime] = mapped_column(UTCDateTime, default=ahora)


class EventoWebhook(Base):
    __tablename__ = "eventos_webhook"
    webhook_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    tipo: Mapped[str] = mapped_column(String(64))
    recibido: Mapped[datetime] = mapped_column(UTCDateTime, default=ahora)
    procesado: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)


def conectar(url: str):
    if url.startswith("sqlite"):
        kwargs = {"connect_args": {"check_same_thread": False}}
    else:
        kwargs = {"pool_pre_ping": True, "connect_args": {"connect_timeout": 5}}
    if url.startswith("postgres://"):  # Render/Heroku usan el prefijo viejo
        url = url.replace("postgres://", "postgresql+psycopg://", 1)
    elif url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+psycopg://", 1)
    # Sin hide_parameters, un error de la base escribe tokens y CLABE en el registro
    return create_engine(url, hide_parameters=True, **kwargs)


def crear_motor(url: str):
    motor = conectar(url)
    migrar(motor)
    return motor, sessionmaker(bind=motor, expire_on_commit=False)


def sesiones_async(url: str):
    """Sesiones con su propio pool para las rutas async.

    Esas rutas piden la conexión en el bucle de eventos: si tuvieran que esperar una, el servidor se
    congelaría. No la esperan porque la sueltan antes de cada await, así que solo usan una a la vez.
    """
    return sessionmaker(bind=conectar(url), expire_on_commit=False)


def migrar(motor) -> None:
    """Aplica las migraciones pendientes en una sola transacción: si algo falla, la base queda como estaba.

    Corre al arrancar porque el plan gratis de Render no tiene un paso previo al despliegue. El candado
    evita que dos procesos migren a la vez.
    """
    cfg = Config(str(Path(__file__).resolve().parent.parent / "alembic.ini"))
    with motor.begin() as con:
        if con.dialect.name == "postgresql":
            con.execute(text("SELECT pg_advisory_xact_lock(7264001)"))
        cfg.attributes["connection"] = con
        command.upgrade(cfg, "head")
