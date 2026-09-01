"""
Unit tests for the create_url and redirect_url Lambda handlers, run against
a moto-mocked DynamoDB table (no real AWS calls, no credentials needed).
"""
import json
import os
import sys
from pathlib import Path

import boto3
import pytest
from moto import mock_aws

os.environ["TABLE_NAME"] = "test-url-shortener"
os.environ.setdefault("AWS_DEFAULT_REGION", "us-east-1")

sys.path.insert(0, str(Path(__file__).parent.parent / "src" / "create_url"))
sys.path.insert(0, str(Path(__file__).parent.parent / "src" / "redirect_url"))


@pytest.fixture
def dynamodb_table():
    with mock_aws():
        client = boto3.client("dynamodb", region_name="us-east-1")
        client.create_table(
            TableName="test-url-shortener",
            KeySchema=[{"AttributeName": "shortCode", "KeyType": "HASH"}],
            AttributeDefinitions=[{"AttributeName": "shortCode", "AttributeType": "S"}],
            BillingMode="PAY_PER_REQUEST",
        )
        yield


def _reload(module_name):
    """create_url and redirect_url both define an `app` module; reload fresh
    per test so each import binds to the current moto-mocked table."""
    if module_name in sys.modules:
        del sys.modules[module_name]
    return __import__(module_name)


class TestCreateUrl:
    def test_creates_short_code_for_valid_url(self, dynamodb_table):
        sys.path.insert(0, str(Path(__file__).parent.parent / "src" / "create_url"))
        create_app = _reload("app")
        event = {"body": json.dumps({"url": "https://example.com/some/long/path"})}
        resp = create_app.handler(event, None)
        assert resp["statusCode"] == 201
        body = json.loads(resp["body"])
        assert len(body["shortCode"]) == 7
        assert body["shortPath"] == f"/{body['shortCode']}"

    def test_rejects_invalid_url(self, dynamodb_table):
        sys.path.insert(0, str(Path(__file__).parent.parent / "src" / "create_url"))
        create_app = _reload("app")
        event = {"body": json.dumps({"url": "not-a-url"})}
        resp = create_app.handler(event, None)
        assert resp["statusCode"] == 400

    def test_rejects_malformed_json_body(self, dynamodb_table):
        sys.path.insert(0, str(Path(__file__).parent.parent / "src" / "create_url"))
        create_app = _reload("app")
        event = {"body": "{not json"}
        resp = create_app.handler(event, None)
        assert resp["statusCode"] == 400

    def test_sets_ttl_when_requested(self, dynamodb_table):
        sys.path.insert(0, str(Path(__file__).parent.parent / "src" / "create_url"))
        create_app = _reload("app")
        event = {"body": json.dumps({"url": "https://example.com/x", "ttl_days": 7})}
        resp = create_app.handler(event, None)
        body = json.loads(resp["body"])
        item = create_app.table.get_item(Key={"shortCode": body["shortCode"]})["Item"]
        assert "expiresAt" in item


class TestRedirectUrl:
    def test_redirects_to_stored_long_url(self, dynamodb_table):
        sys.path.insert(0, str(Path(__file__).parent.parent / "src" / "create_url"))
        create_app = _reload("app")
        create_event = {"body": json.dumps({"url": "https://example.com/target"})}
        code = json.loads(create_app.handler(create_event, None)["body"])["shortCode"]

        sys.path.insert(0, str(Path(__file__).parent.parent / "src" / "redirect_url"))
        redirect_app = _reload("app")
        resp = redirect_app.handler({"pathParameters": {"shortCode": code}}, None)
        assert resp["statusCode"] == 301
        assert resp["headers"]["Location"] == "https://example.com/target"

    def test_increments_click_counter_on_redirect(self, dynamodb_table):
        sys.path.insert(0, str(Path(__file__).parent.parent / "src" / "create_url"))
        create_app = _reload("app")
        create_event = {"body": json.dumps({"url": "https://example.com/target"})}
        code = json.loads(create_app.handler(create_event, None)["body"])["shortCode"]

        sys.path.insert(0, str(Path(__file__).parent.parent / "src" / "redirect_url"))
        redirect_app = _reload("app")
        redirect_app.handler({"pathParameters": {"shortCode": code}}, None)
        redirect_app.handler({"pathParameters": {"shortCode": code}}, None)
        item = redirect_app.table.get_item(Key={"shortCode": code})["Item"]
        assert item["clicks"] == 2

    def test_404_for_unknown_code(self, dynamodb_table):
        sys.path.insert(0, str(Path(__file__).parent.parent / "src" / "redirect_url"))
        redirect_app = _reload("app")
        resp = redirect_app.handler({"pathParameters": {"shortCode": "ghost99"}}, None)
        assert resp["statusCode"] == 404

    def test_400_when_short_code_missing(self, dynamodb_table):
        sys.path.insert(0, str(Path(__file__).parent.parent / "src" / "redirect_url"))
        redirect_app = _reload("app")
        resp = redirect_app.handler({"pathParameters": {}}, None)
        assert resp["statusCode"] == 400
