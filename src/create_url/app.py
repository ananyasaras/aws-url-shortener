"""
POST /shorten
Body: {"url": "https://example.com/some/long/path", "ttl_days": 30 (optional)}
Returns: {"shortCode": "aZ3kQ1", "shortUrl": "<cloudfront-domain>/aZ3kQ1"}
"""
import json
import logging
import os
import random
import string
import time

import boto3
from botocore.exceptions import ClientError

logger = logging.getLogger()
logger.setLevel(os.environ.get("LOG_LEVEL", "INFO"))

dynamodb = boto3.resource("dynamodb")
table = dynamodb.Table(os.environ["TABLE_NAME"])

ALPHABET = string.ascii_letters + string.digits
CODE_LENGTH = 7
MAX_ATTEMPTS = 5


def _generate_code() -> str:
    return "".join(random.choices(ALPHABET, k=CODE_LENGTH))


def _is_valid_url(url: str) -> bool:
    return isinstance(url, str) and (url.startswith("http://") or url.startswith("https://")) and len(url) < 2048


def handler(event, context):
    try:
        body = json.loads(event.get("body") or "{}")
    except json.JSONDecodeError:
        return _response(400, {"error": "Invalid JSON body"})

    long_url = body.get("url")
    ttl_days = body.get("ttl_days")

    if not _is_valid_url(long_url):
        return _response(400, {"error": "Field 'url' must be a valid http(s) URL"})

    for attempt in range(MAX_ATTEMPTS):
        short_code = _generate_code()
        item = {
            "shortCode": short_code,
            "longUrl": long_url,
            "createdAt": int(time.time()),
            "clicks": 0,
        }
        if ttl_days:
            item["expiresAt"] = int(time.time()) + int(ttl_days) * 86400

        try:
            table.put_item(
                Item=item,
                ConditionExpression="attribute_not_exists(shortCode)",
            )
            logger.info("Created short code %s (attempt %d)", short_code, attempt + 1)
            return _response(201, {
                "shortCode": short_code,
                "shortPath": f"/{short_code}",
            })
        except ClientError as e:
            if e.response["Error"]["Code"] == "ConditionalCheckFailedException":
                # Collision on random code; retry with a new one.
                continue
            logger.exception("DynamoDB error")
            return _response(500, {"error": "Internal error"})

    logger.error("Exhausted retries generating a unique short code")
    return _response(503, {"error": "Could not allocate a short code, try again"})


def _response(status_code, body_dict):
    return {
        "statusCode": status_code,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(body_dict),
    }
