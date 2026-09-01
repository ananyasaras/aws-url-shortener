"""
GET /{shortCode}
Looks up the long URL and returns a 301 redirect.
Also increments a click counter (fire-and-forget, best-effort).
"""
import logging
import os

import boto3

logger = logging.getLogger()
logger.setLevel(os.environ.get("LOG_LEVEL", "INFO"))

dynamodb = boto3.resource("dynamodb")
table = dynamodb.Table(os.environ["TABLE_NAME"])


def handler(event, context):
    short_code = (event.get("pathParameters") or {}).get("shortCode")
    if not short_code:
        return _response(400, "Missing short code")

    try:
        result = table.get_item(Key={"shortCode": short_code})
    except Exception:
        logger.exception("DynamoDB lookup failed")
        return _response(500, "Internal error")

    item = result.get("Item")
    if not item:
        return _response(404, "Short URL not found")

    long_url = item["longUrl"]

    # Best-effort click tracking; don't fail the redirect if this errors.
    try:
        table.update_item(
            Key={"shortCode": short_code},
            UpdateExpression="ADD clicks :inc",
            ExpressionAttributeValues={":inc": 1},
        )
    except Exception:
        logger.warning("Failed to increment click count for %s", short_code)

    return {
        "statusCode": 301,
        "headers": {
            "Location": long_url,
            "Cache-Control": "no-store",
        },
        "body": "",
    }


def _response(status_code, message):
    return {
        "statusCode": status_code,
        "headers": {"Content-Type": "text/plain"},
        "body": message,
    }
