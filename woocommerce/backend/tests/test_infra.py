"""La plantilla de CDK trae lo que pide el bounty: API Gateway + Lambda Python + DynamoDB."""
import pytest

cdk = pytest.importorskip("aws_cdk")
from aws_cdk.assertions import Match, Template  # noqa: E402

from infra.stack import RUTAS_API, TramaWooStack  # noqa: E402


@pytest.fixture(scope="module")
def plantilla():
    app = cdk.App()
    return Template.from_stack(TramaWooStack(app, "Prueba"))


def test_lambdas_en_python(plantilla):
    plantilla.resource_count_is("AWS::Lambda::Function", 3)
    plantilla.all_resources_properties("AWS::Lambda::Function", {"Runtime": "python3.12"})


def test_tabla_dynamodb_con_indices(plantilla):
    plantilla.has_resource_properties("AWS::DynamoDB::Table", {
        "BillingMode": "PAY_PER_REQUEST",
        "GlobalSecondaryIndexes": Match.array_with([Match.object_like({"IndexName": "gsi1"}),
                                                    Match.object_like({"IndexName": "gsi2"})]),
        "TimeToLiveSpecification": {"AttributeName": "ttl", "Enabled": True},
    })


def test_api_gateway_con_todas_las_rutas(plantilla):
    plantilla.resource_count_is("AWS::ApiGatewayV2::Api", 1)
    plantilla.resource_count_is("AWS::ApiGatewayV2::Route", len(RUTAS_API) + 1)
    plantilla.has_resource_properties("AWS::ApiGatewayV2::Route", {"RouteKey": "POST /v1/webhooks/{tienda}"})


def test_barrido_programado_y_llave_kms(plantilla):
    plantilla.has_resource_properties("AWS::Events::Rule", {"ScheduleExpression": "rate(5 minutes)"})
    plantilla.has_resource_properties("AWS::KMS::Key", {"EnableKeyRotation": True})


def test_alta_de_tiendas_con_limite_propio(plantilla):
    plantilla.has_resource_properties("AWS::ApiGatewayV2::Stage", {
        "RouteSettings": {"POST /v1/tiendas": {"ThrottlingBurstLimit": 2, "ThrottlingRateLimit": 1}}})
