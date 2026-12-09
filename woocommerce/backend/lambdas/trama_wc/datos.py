"""Acceso a DynamoDB (una sola tabla) y cifrado de secretos con KMS.

Llaves de la tabla (pk / sk = "META" salvo que se diga otra cosa):
  TIENDA#{tid}            tienda: hash del token, llave de pey y secretos cifrados, contador numRef
  PEDIDO#{tid}#{ref}      pedido de WooCommerce con sus etapas y versión (bloqueo optimista)
  COBRO#{cid}             cobro CoDi; gsi1 = PEY#{pey_id}; gsi2 = PENDIENTE/expira mientras está pendiente
  TX#{transactionId}      una transacción de pey solo se aplica una vez
  WH#{tid}#{webhook-id}   avisos de pey ya procesados (con TTL)
"""
from __future__ import annotations

import base64
import os
import time
from typing import Any

import boto3
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

TTL_AVISOS = 7 * 24 * 3600


class Conflicto(Exception):
    """Otra petición cambió el registro al mismo tiempo."""


class Datos:
    def __init__(self, tabla: str | None = None, kms_key_id: str | None = None, region: str | None = None):
        region = region or os.environ.get("AWS_REGION", "us-east-1")
        self.tabla = boto3.resource("dynamodb", region_name=region).Table(tabla or os.environ["TABLA"])
        self._kms = boto3.client("kms", region_name=region)
        self._kms_key = kms_key_id or os.environ["KMS_KEY_ID"]

    # ------------------------------------------------------------ cifrado
    def cifrar(self, texto: str, tid: str) -> str:
        r = self._kms.encrypt(KeyId=self._kms_key, Plaintext=texto.encode(), EncryptionContext={"tienda": tid})
        return base64.b64encode(r["CiphertextBlob"]).decode()

    def descifrar(self, cifrado: str, tid: str) -> str:
        r = self._kms.decrypt(CiphertextBlob=base64.b64decode(cifrado), EncryptionContext={"tienda": tid})
        return r["Plaintext"].decode()

    # ------------------------------------------------------------ genérico
    def _get(self, pk: str) -> dict | None:
        return self.tabla.get_item(Key={"pk": pk, "sk": "META"}, ConsistentRead=True).get("Item")

    def _put_nuevo(self, item: dict) -> bool:
        try:
            self.tabla.put_item(Item={"sk": "META", **item}, ConditionExpression="attribute_not_exists(pk)")
            return True
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
                return False
            raise

    # ------------------------------------------------------------ tiendas
    def crear_tienda(self, item: dict) -> None:
        if not self._put_nuevo({"pk": f"TIENDA#{item['tid']}", **item}):
            raise Conflicto("La tienda ya existe")

    def tienda(self, tid: str) -> dict | None:
        return self._get(f"TIENDA#{tid}")

    def actualizar_tienda(self, tid: str, cambios: dict) -> None:
        nombres = {f"#k{i}": k for i, k in enumerate(cambios)}
        valores = {f":v{i}": v for i, v in enumerate(cambios.values())}
        expr = "SET " + ", ".join(f"#k{i} = :v{i}" for i in range(len(cambios)))
        self.tabla.update_item(Key={"pk": f"TIENDA#{tid}", "sk": "META"}, UpdateExpression=expr,
                               ExpressionAttributeNames=nombres, ExpressionAttributeValues=valores,
                               ConditionExpression="attribute_exists(pk)")

    def siguiente_num_ref(self, tid: str) -> str:
        r = self.tabla.update_item(Key={"pk": f"TIENDA#{tid}", "sk": "META"}, UpdateExpression="ADD contador :uno",
                                   ExpressionAttributeValues={":uno": 1}, ReturnValues="UPDATED_NEW")
        return str(int(r["Attributes"]["contador"]) % 10_000_000 or 1)  # pey pide de 1 a 7 dígitos

    # ------------------------------------------------------------ pedidos
    def pedido(self, tid: str, ref: str) -> dict | None:
        return self._get(f"PEDIDO#{tid}#{ref}")

    def crear_pedido(self, item: dict) -> bool:
        return self._put_nuevo({"pk": f"PEDIDO#{item['tid']}#{item['ref']}", "version": 1, **item})

    def guardar_pedido(self, pedido: dict) -> None:
        """Guarda solo si nadie lo cambió desde que se leyó (version)."""
        anterior = pedido["version"]
        nuevo = {**pedido, "version": anterior + 1}
        try:
            self.tabla.put_item(Item=nuevo, ConditionExpression="version = :v",
                                ExpressionAttributeValues={":v": anterior})
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
                raise Conflicto("El pedido cambió mientras se actualizaba") from exc
            raise
        pedido["version"] = anterior + 1

    # ------------------------------------------------------------ cobros
    def crear_cobro(self, cobro: dict) -> None:
        item = {"pk": f"COBRO#{cobro['cid']}", "gsi1pk": f"PEY#{cobro['pey_id']}", **cobro}
        if cobro["estado"] == "pendiente":
            item.update(gsi2pk="PENDIENTE", gsi2sk=cobro["expira"])
        self._put_nuevo(item)

    def cobro(self, cid: str) -> dict | None:
        return self._get(f"COBRO#{cid}")

    def cobro_por_pey(self, pey_id: str) -> dict | None:
        r = self.tabla.query(IndexName="gsi1", KeyConditionExpression=Key("gsi1pk").eq(f"PEY#{pey_id}"), Limit=1)
        items = r.get("Items", [])
        return self._get(items[0]["pk"]) if items else None  # el índice solo trae las llaves

    def cerrar_cobro(self, cid: str, estado: str) -> None:
        """Saca el cobro del índice de pendientes."""
        self.tabla.update_item(Key={"pk": f"COBRO#{cid}", "sk": "META"},
                               UpdateExpression="SET estado = :e REMOVE gsi2pk, gsi2sk",
                               ExpressionAttributeValues={":e": estado})

    def cobros_vencidos(self, hasta_iso: str, limite: int = 50) -> list[dict]:
        r = self.tabla.query(IndexName="gsi2", Limit=limite,
                             KeyConditionExpression=Key("gsi2pk").eq("PENDIENTE") & Key("gsi2sk").lte(hasta_iso))
        return r.get("Items", [])

    # ------------------------------------------------------------ idempotencia
    def reservar_transaccion(self, tx_id: str, datos: dict[str, Any]) -> bool:
        return self._put_nuevo({"pk": f"TX#{tx_id}", **datos})

    def aviso_visto(self, tid: str, webhook_id: str) -> bool:
        return self._get(f"WH#{tid}#{webhook_id}") is not None

    def marcar_aviso(self, tid: str, webhook_id: str, resultado: str) -> None:
        self.tabla.put_item(Item={"pk": f"WH#{tid}#{webhook_id}", "sk": "META", "resultado": resultado,
                                  "ttl": int(time.time()) + TTL_AVISOS})
