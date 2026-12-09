import importlib
import sys
from pathlib import Path

import boto3
import pytest
from moto import mock_aws

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

REGION = "ap-southeast-2"


@pytest.fixture
def client(monkeypatch):
    # Fake settings so nothing can reach a real AWS account
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setenv("AWS_DEFAULT_REGION", REGION)
    monkeypatch.setenv("AWS_REGION", REGION)
    monkeypatch.setenv("FLASK_SECRET", "test-secret")
    monkeypatch.setenv("S3_BUCKET", "test-artwork")

    with mock_aws():
        ddb = boto3.client("dynamodb", region_name=REGION)
        ddb.create_table(
            TableName="Login",
            KeySchema=[{"AttributeName": "email", "KeyType": "HASH"}],
            AttributeDefinitions=[{"AttributeName": "email", "AttributeType": "S"}],
            BillingMode="PAY_PER_REQUEST",
        )
        ddb.create_table(
            TableName="Subscription",
            KeySchema=[
                {"AttributeName": "emailId", "KeyType": "HASH"},
                {"AttributeName": "title_album", "KeyType": "RANGE"},
            ],
            AttributeDefinitions=[
                {"AttributeName": "emailId", "AttributeType": "S"},
                {"AttributeName": "title_album", "AttributeType": "S"},
            ],
            BillingMode="PAY_PER_REQUEST",
        )
        import app as app_module
        importlib.reload(app_module)   # re-create boto3 clients inside the mock
        app_module.app.config["TESTING"] = True
        yield app_module.app.test_client()
