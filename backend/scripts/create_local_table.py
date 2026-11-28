"""Create (or upgrade) the local DynamoDB table without contacting AWS."""

import os
import time
from urllib.parse import urlparse

import boto3
from botocore.exceptions import ClientError, ConnectionClosedError, EndpointConnectionError

from study_planner_api.table_schema import ensure_plans_index, table_definition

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
        dynamodb.create_table(**table_definition(table_name))
        dynamodb.get_waiter("table_exists").wait(TableName=table_name)
        print(f"Created local DynamoDB table: {table_name}")
        break
    except ClientError as error:
        if error.response["Error"]["Code"] != "ResourceInUseException":
            raise
        print(f"Local DynamoDB table already exists: {table_name}")
        if ensure_plans_index(dynamodb, table_name):
            print("Added the plans-by-learner index to the existing local table")
        break
    except (ConnectionClosedError, EndpointConnectionError):
        if attempt == 29:
            raise
        time.sleep(0.5)
