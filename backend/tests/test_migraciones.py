"""Una base vacía y una base de antes de las migraciones deben terminar con el mismo esquema y sin perder datos."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import inspect, text

from app.db import Base, conectar, crear_motor, migrar

ESQUEMAS = Path(__file__).parent / "esquemas"
ANTES = """
INSERT INTO pedidos (id, token, cliente, descripcion, total, creado, cancelado, demo)
  VALUES (1, 'tok', 'Ana', 'Mesa', 12000, '2026-12-01 10:00:00', false, false);
INSERT INTO etapas (id, pedido_id, orden, nombre, al_pagar, monto, pagado, estado)
  VALUES (1, 1, 1, 'Anticipo', '', 12000, 8000, 'por_cobrar');
INSERT INTO cobros (id, etapa_id, metodo, pey_id, monto, estado, creado, expira, num_ref)
  VALUES (1, 1, 'qr', 'idc-1', 8000, 'pagado', '2026-12-01 10:00:00', '2026-12-01 10:10:00', '1');
INSERT INTO pagos (id, transaction_id, cobro_id, monto, pagado, extra, excedente, devuelto)
  VALUES (1, 'tx-1', 1, 8000, '2026-12-01 10:05:00', false, 0, false);
"""


def ejecutar(motor, sql):
    with motor.begin() as con:
        for orden in sql.split(";"):
            if orden.strip():
                con.execute(text(orden))


def base_previa(url):
    motor = conectar(url)
    ejecutar(motor, (ESQUEMAS / f"esquema_previo.{motor.dialect.name}.sql").read_text())
    return motor


def diferencias(motor):
    with motor.connect() as con:
        return compare_metadata(MigrationContext.configure(con), Base.metadata)


def test_base_vacia_queda_igual_que_los_modelos(url_db):
    motor, _ = crear_motor(url_db)
    assert diferencias(motor) == []


def test_base_previa_queda_igual_que_los_modelos_y_conserva_los_datos(url_db):
    motor = base_previa(url_db)
    ejecutar(motor, ANTES)
    migrar(motor)
    assert diferencias(motor) == []
    with motor.connect() as con:
        assert con.scalar(text("SELECT pagado FROM etapas")) == 8000
        assert con.scalar(text("SELECT transaction_id FROM pagos")) == "tx-1"


def test_base_de_antes_de_las_cuentas_de_negocio(url_db):
    motor = base_previa(url_db)
    ejecutar(motor, ANTES)
    if motor.dialect.name == "sqlite":
        # SQLite no quita una columna con llave foránea: se arma la tabla sin ella
        ejecutar(motor, """
            CREATE TABLE p2 AS SELECT id, token, cliente, descripcion, total, creado, cancelado, demo FROM pedidos;
            DROP TABLE pedidos;
            CREATE TABLE pedidos (id INTEGER NOT NULL PRIMARY KEY, token VARCHAR(64) NOT NULL,
              cliente VARCHAR(120) NOT NULL, descripcion TEXT NOT NULL, total NUMERIC(12, 2) NOT NULL,
              creado DATETIME NOT NULL, cancelado BOOLEAN NOT NULL, demo BOOLEAN NOT NULL);
            INSERT INTO pedidos SELECT * FROM p2;
            DROP TABLE p2""")
    else:
        ejecutar(motor, "ALTER TABLE pedidos DROP COLUMN negocio_id")
    migrar(motor)
    assert diferencias(motor) == []
    with motor.connect() as con:
        assert con.execute(text("SELECT token, negocio_id FROM pedidos")).one() == ("tok", None)


def test_migrar_dos_veces_no_cambia_nada(url_db):
    motor, _ = crear_motor(url_db)
    migrar(motor)
    with motor.connect() as con:
        assert con.scalar(text("SELECT count(*) FROM alembic_version")) == 1
    assert "pagos" in inspect(motor).get_table_names()


def test_dos_procesos_que_arrancan_a_la_vez(url_db):
    if url_db.startswith("sqlite"):
        pytest.skip("SQLite se usa con un solo proceso")
    with ThreadPoolExecutor(4) as hilos:
        motores = list(hilos.map(lambda _: crear_motor(url_db)[0], range(4)))
    assert diferencias(motores[0]) == []


def test_dos_cobros_vivos_de_una_base_previa_dejan_vivo_el_ultimo(url_db):
    motor = base_previa(url_db)
    ejecutar(motor, ANTES)
    ejecutar(motor, """
        INSERT INTO cobros (id, etapa_id, metodo, pey_id, monto, estado, creado, expira, num_ref) VALUES
          (2, 1, 'qr', 'idc-2', 4000, 'pendiente', '2026-12-01 11:00:00', '2026-12-01 11:10:00', '2'),
          (3, 1, 'push', 'tx-3', 4000, 'pendiente', '2026-12-01 11:01:00', '2026-12-01 11:11:00', '3')""")
    migrar(motor)
    with motor.connect() as con:
        assert list(con.scalars(text("SELECT estado FROM cobros ORDER BY id"))) == ["pagado", "reemplazado", "pendiente"]
