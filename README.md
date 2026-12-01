# URL Shortener Pro — Production-Minded Serverless Architecture

A serverless URL shortener that goes beyond a basic Lambda demo: it adds a
CDN edge layer, least-privilege IAM, and real observability — the pieces
that separate a toy project from something you'd actually run.

## Architecture
```mermaid
flowchart LR
    Client([Client]) -->|HTTPS| CF[CloudFront<br/>CDN + cache policy]
    CF --> APIGW[API Gateway]
    APIGW -->|POST /shorten| CREATE[CreateUrlFunction<br/>Lambda]
    APIGW -->|GET /shortCode| REDIR[RedirectFunction<br/>Lambda]
    CREATE -->|write-only policy| DDB[(DynamoDB<br/>TTL + PITR + encryption)]
    REDIR -->|read policy| DDB
    CF -.->|access logs| S3[(S3 logs bucket)]
    CREATE -.-> CW[CloudWatch<br/>logs + dashboard]
    REDIR -.-> CW
    APIGW -.->|access logs| CW
    CW -->|3 alarms: errors, throttles, 5xx| SNS[SNS topic]
    SNS --> EMAIL([Email alert])
```

- **POST /shorten** → `CreateUrlFunction` writes a new short code to DynamoDB
  (collision-safe via conditional writes + retry).
- **GET /{shortCode}** → `RedirectFunction` looks up the long URL and issues
  a 301, with best-effort click tracking.
- **CloudFront** sits in front of API Gateway so repeated redirects are
  served from the edge instead of round-tripping to Lambda every time, and
  gives you a single HTTPS domain with gzip/brotli compression.

## What makes this "leveled up" vs. the basic version

| Area | Basic version | This version |
|---|---|---|
| CDN | None — API Gateway hit directly | CloudFront distribution with a custom cache policy, access logging to S3, HTTP/2 |
| IAM | Broad Lambda execution role | Per-function least-privilege policies (`DynamoDBWritePolicy` scoped to one table for create, `DynamoDBReadPolicy` for redirect — no wildcard `dynamodb:*`) |
| Observability | CloudWatch Logs only (default) | Custom dashboard (invocations, errors, latency, DynamoDB capacity), 3 alarms (Lambda errors, throttles, API 5xx) wired to an SNS topic, structured API Gateway access logs, X-Ray tracing enabled |
| Data hygiene | N/A | DynamoDB TTL for expiring links, point-in-time recovery, encryption at rest |

## Deploying

Requires the [AWS SAM CLI](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/install-sam-cli.html)
and AWS credentials configured locally.

```bash
sam build
sam deploy --guided \
  --parameter-overrides AlarmEmail=you@example.com
```

`sam deploy --guided` will prompt for a stack name and region, then create
a `samconfig.toml` you can reuse for subsequent deploys (`sam deploy`).

## Usage

```bash
# Create a short link
curl -X POST https://<cloudfront-domain>/shorten \
  -H "Content-Type: application/json" \
  -d '{"url": "https://example.com/a/very/long/path", "ttl_days": 30}'

# → {"shortCode": "aZ3kQ1", "shortPath": "/aZ3kQ1"}

# Follow it
curl -I https://<cloudfront-domain>/aZ3kQ1
# → HTTP/1.1 301 Location: https://example.com/a/very/long/path
```

## Testing

Both Lambda handlers are unit-tested against a `moto`-mocked DynamoDB
table — no real AWS calls, no credentials needed:

```bash
pip install -r requirements-dev.txt
pytest tests/ -v
```

8 tests covering: short-code creation, URL validation, malformed input,
optional TTL expiry, redirect resolution, click-counter increments, and
404/400 error paths.

## Cost & cleanup

Everything here is pay-per-request (DynamoDB on-demand, Lambda, API Gateway),
so an idle stack costs close to nothing. Tear it down with:

```bash
sam delete
```

## Project structure

```
template.yaml               # SAM/CloudFormation: all infra as code
src/create_url/app.py        # POST /shorten handler
src/redirect_url/app.py      # GET /{shortCode} handler
tests/test_handlers.py       # moto-mocked unit tests for both handlers
requirements.txt
requirements-dev.txt
```
