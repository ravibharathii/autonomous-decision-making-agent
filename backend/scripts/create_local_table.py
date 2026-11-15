"""Create the local Slice 1 DynamoDB table without contacting AWS."""

import os
import time
from urllib.parse import urlparse

import boto3
from botocore.exceptions import ClientError, ConnectionClosedError, EndpointConnectionError

endpoint = os.getenv("DYNAMODB_ENDPOINT_URL", "http://127.0.0.1:8001")
table_name = os.getenv("DYNAMODB_TABLE_NAME", "study-planner")
hostname = urlparse(endpoint).hostname

if hostname not in {"localhost", "127.0.0.1"}:
    raise SystemExit("Refusing to create a table: DYNAMODB_ENDPOINT_URL must be local")

dynamodb = boto3.client(
    "dynamodb",
    endpoint_url=endpoint,
    region_name="us-east-1",
    aws_access_key_id="local",
    aws_secret_access_key="local",
)

for attempt in range(30):
    try:
        dynamodb.create_table(
            TableName=table_name,
            KeySchema=[
                {"AttributeName": "PK", "KeyType": "HASH"},
                {"AttributeName": "SK", "KeyType": "RANGE"},
            ],
            AttributeDefinitions=[
                {"AttributeName": "PK", "AttributeType": "S"},
                {"AttributeName": "SK", "AttributeType": "S"},
            ],
            BillingMode="PAY_PER_REQUEST",
        )
        dynamodb.get_waiter("table_exists").wait(TableName=table_name)
        print(f"Created local DynamoDB table: {table_name}")
        break
    except ClientError as error:
        if error.response["Error"]["Code"] != "ResourceInUseException":
            raise
        print(f"Local DynamoDB table already exists: {table_name}")
        break
    except (ConnectionClosedError, EndpointConnectionError):
        if attempt == 29:
            raise
        time.sleep(0.5)
