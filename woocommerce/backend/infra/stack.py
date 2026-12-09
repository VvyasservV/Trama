"""Infraestructura de Trama para WooCommerce con AWS CDK.

API Gateway (HTTP API) -> Lambda Python 3.12 -> DynamoDB, llaves de pey cifradas con KMS,
y un barrido cada 5 minutos con EventBridge para pagos cuyo webhook no llegó.
"""
from __future__ import annotations

from pathlib import Path

from aws_cdk import CfnOutput, Duration, RemovalPolicy, Stack
from aws_cdk import aws_apigatewayv2 as apigw
from aws_cdk import aws_apigatewayv2_integrations as integ
from aws_cdk import aws_dynamodb as ddb
from aws_cdk import aws_events as events
from aws_cdk import aws_events_targets as targets
from aws_cdk import aws_kms as kms
from aws_cdk import aws_lambda as lambda_
from aws_cdk import aws_logs as logs
from constructs import Construct

CODIGO = str(Path(__file__).resolve().parent.parent / "lambdas")

RUTAS_API = [
    ("GET", "/v1/salud"),
    ("POST", "/v1/tiendas"),
    ("GET", "/v1/tienda"),
    ("PATCH", "/v1/tienda"),
    ("POST", "/v1/pedidos"),
    ("GET", "/v1/pedidos/{ref}"),
    ("POST", "/v1/pedidos/{ref}/cobros"),
    ("POST", "/v1/pedidos/{ref}/etapas/{orden}/habilitar"),
]


class TramaWooStack(Stack):
    def __init__(self, scope: Construct, cid: str, *, pey_base_url: str = "https://api.pey.mx",
                 codigo_registro: str = "", **kwargs):
        super().__init__(scope, cid, **kwargs)

        tabla = ddb.Table(
            self, "Tabla",
            partition_key=ddb.Attribute(name="pk", type=ddb.AttributeType.STRING),
            sort_key=ddb.Attribute(name="sk", type=ddb.AttributeType.STRING),
            billing_mode=ddb.BillingMode.PAY_PER_REQUEST,
            time_to_live_attribute="ttl",
            point_in_time_recovery_specification=ddb.PointInTimeRecoverySpecification(
                point_in_time_recovery_enabled=True),
            removal_policy=RemovalPolicy.RETAIN,
        )
        tabla.add_global_secondary_index(
            index_name="gsi1", partition_key=ddb.Attribute(name="gsi1pk", type=ddb.AttributeType.STRING),
            projection_type=ddb.ProjectionType.KEYS_ONLY)
        tabla.add_global_secondary_index(
            index_name="gsi2", partition_key=ddb.Attribute(name="gsi2pk", type=ddb.AttributeType.STRING),
            sort_key=ddb.Attribute(name="gsi2sk", type=ddb.AttributeType.STRING))

        llave = kms.Key(self, "LlaveSecretos", enable_key_rotation=True,
                        description="Cifra las API keys de pey y secretos de cada tienda",
                        removal_policy=RemovalPolicy.RETAIN)

        api = apigw.HttpApi(
            self, "Api", api_name="trama-woocommerce",
            cors_preflight=apigw.CorsPreflightOptions(allow_origins=["*"], allow_headers=["authorization", "content-type"],
                                                      allow_methods=[apigw.CorsHttpMethod.ANY]),
        )
        # Límite de peticiones para que nadie sature la API ni gaste la cuota de pey
        etapa = api.default_stage.node.default_child
        etapa.default_route_settings = apigw.CfnStage.RouteSettingsProperty(
            throttling_burst_limit=50, throttling_rate_limit=20)
        # El alta de tiendas casi no se usa: límite mucho más bajo para frenar registros automatizados
        etapa.route_settings = {"POST /v1/tiendas": {"ThrottlingBurstLimit": 2, "ThrottlingRateLimit": 1}}

        entorno = {"TABLA": tabla.table_name, "KMS_KEY_ID": llave.key_id, "PEY_BASE_URL": pey_base_url,
                   "URL_PUBLICA": api.api_endpoint, "CODIGO_REGISTRO": codigo_registro}

        def funcion(nombre: str, handler: str, timeout: int = 20) -> lambda_.Function:
            fn = lambda_.Function(
                self, nombre, runtime=lambda_.Runtime.PYTHON_3_12, architecture=lambda_.Architecture.ARM_64,
                handler=f"trama_wc.handlers.{handler}", code=lambda_.Code.from_asset(CODIGO),
                timeout=Duration.seconds(timeout), memory_size=256, environment=entorno,
                log_group=logs.LogGroup(self, f"Logs{nombre}", retention=logs.RetentionDays.ONE_MONTH,
                                        removal_policy=RemovalPolicy.DESTROY),
            )
            tabla.grant_read_write_data(fn)
            llave.grant_encrypt_decrypt(fn)
            return fn

        fn_api = funcion("FnApi", "api")
        fn_webhook = funcion("FnWebhook", "webhook")
        fn_barrido = funcion("FnBarrido", "barrido", timeout=60)

        integ_api = integ.HttpLambdaIntegration("IntegApi", fn_api)
        for metodo, ruta in RUTAS_API:
            api.add_routes(path=ruta, methods=[apigw.HttpMethod(metodo)], integration=integ_api)
        api.add_routes(path="/v1/webhooks/{tienda}", methods=[apigw.HttpMethod.POST],
                       integration=integ.HttpLambdaIntegration("IntegWebhook", fn_webhook))

        events.Rule(self, "CadaCincoMinutos", schedule=events.Schedule.rate(Duration.minutes(5)),
                    targets=[targets.LambdaFunction(fn_barrido)])

        CfnOutput(self, "UrlApi", value=api.api_endpoint, description="Pégala en los ajustes del plugin")
        CfnOutput(self, "NombreTabla", value=tabla.table_name)
