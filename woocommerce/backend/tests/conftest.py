import base64
import os
import secrets
import time

import boto3
import pytest
from moto import mock_aws

os.environ.setdefault("AWS_DEFAULT_REGION", "us-east-1")
os.environ.setdefault("AWS_REGION", "us-east-1")
os.environ.setdefault("AWS_ACCESS_KEY_ID", "prueba")
os.environ.setdefault("AWS_SECRET_ACCESS_KEY", "prueba")

from trama_wc.datos import Datos  # noqa: E402
from trama_wc.logica import Servicio  # noqa: E402
from trama_wc.pey import PeyError  # noqa: E402

# Secreto de mentiras, nuevo en cada corrida (nada real va en el repo)
SECRETO_WH = "whsec_" + base64.b64encode(os.urandom(24)).decode()


class PeyFalso:
    """Imita la API de pey en memoria (como PeySimulado de Trama)."""

    def __init__(self):
        self.cobros: dict[str, dict] = {}
        self.transacciones: dict[str, dict] = {}
        self.fallar_con: PeyError | None = None
        self.llaves_usadas: list[str] = []

    def crear_qr(self, monto, concepto, num_ref, expiracion, metadata):
        if self.fallar_con:
            raise self.fallar_con
        idc = secrets.token_hex(5)
        self.cobros[idc] = {"tipo": "qr", "monto": monto, "concepto": concepto, "num_ref": num_ref, "metadata": metadata}
        return {"id": idc, "qrString": f'{{"IDC":"{idc}"}}', "qrImage": "iVBORw0KGgo="}

    def crear_push(self, monto, telefono, concepto, num_ref, expiracion, metadata):
        tx = secrets.token_hex(13)
        self.cobros[tx] = {"tipo": "push", "monto": monto, "concepto": concepto, "num_ref": num_ref, "metadata": metadata}
        self.transacciones[tx] = self._tx(tx, monto, "PENDING", tx)
        return {"transactionId": tx}

    def _tx(self, tx, monto, estado, payable, moneda="MXN"):
        return {"id": tx, "status": estado, "amount": float(monto), "currency": moneda, "payableId": payable,
                "datePaid": int(time.time()), "metadata": {"clabe": "002180700000000019"}}

    def pagar(self, pey_id, monto=None, moneda="MXN"):
        """Simula que el cliente pagó; regresa el evento que mandaría pey por webhook."""
        c = self.cobros[pey_id]
        monto = c["monto"] if monto is None else monto
        if c["tipo"] == "qr":
            tx = secrets.token_hex(13)
            self.transacciones[tx] = self._tx(tx, monto, "PAID", pey_id, moneda)
            return {"type": "codi.qr.payment_received", "codiQrId": pey_id, "transactionId": tx}
        self.transacciones[pey_id].update(status="PAID", amount=float(monto))
        return {"type": "codi.pn.payment_received", "transactionId": pey_id}

    def transaccion(self, transaction_id):
        if self.fallar_con:
            raise self.fallar_con
        if transaction_id not in self.transacciones:
            raise PeyError("Transaction not found", "NOT_FOUND", None, 404)
        return self.transacciones[transaction_id]

    def transacciones_qr(self, idc):
        return [t for t in self.transacciones.values() if t["payableId"] == idc]


def crear_tabla(nombre="trama-wc"):
    ddb = boto3.client("dynamodb")
    ddb.create_table(
        TableName=nombre, BillingMode="PAY_PER_REQUEST",
        AttributeDefinitions=[{"AttributeName": n, "AttributeType": "S"} for n in ("pk", "sk", "gsi1pk", "gsi2pk", "gsi2sk")],
        KeySchema=[{"AttributeName": "pk", "KeyType": "HASH"}, {"AttributeName": "sk", "KeyType": "RANGE"}],
        GlobalSecondaryIndexes=[
            {"IndexName": "gsi1", "KeySchema": [{"AttributeName": "gsi1pk", "KeyType": "HASH"}],
             "Projection": {"ProjectionType": "KEYS_ONLY"}},
            {"IndexName": "gsi2", "KeySchema": [{"AttributeName": "gsi2pk", "KeyType": "HASH"},
                                                {"AttributeName": "gsi2sk", "KeyType": "RANGE"}],
             "Projection": {"ProjectionType": "ALL"}},
        ],
    )
    return nombre


@pytest.fixture
def aws():
    with mock_aws():
        tabla = crear_tabla()
        key = boto3.client("kms").create_key()["KeyMetadata"]["KeyId"]
        os.environ["TABLA"], os.environ["KMS_KEY_ID"] = tabla, key
        yield


@pytest.fixture
def pey():
    return PeyFalso()


@pytest.fixture
def servicio(aws, pey):
    s = Servicio(Datos(), lambda key, bank: (pey.llaves_usadas.append(key), pey)[1], "https://api.ejemplo.mx")
    s.avisos = []
    s.avisador = lambda url, cuerpo, headers: s.avisos.append((url, cuerpo, headers))
    return s


@pytest.fixture
def tienda(servicio):
    r = servicio.registrar_tienda("Carpintería Nogal", "sk_live_prueba", SECRETO_WH, "https://tienda.mx/wp-json/trama/v1/aviso")
    return servicio.autenticar(r["token"])
