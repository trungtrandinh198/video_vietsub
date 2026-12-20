import re
from datetime import UTC, datetime, timedelta

import google.auth
import httpx
from google.auth.exceptions import DefaultCredentialsError, RefreshError, TransportError
from google.auth.transport.requests import Request as GoogleAuthRequest

from ..errors import AppError

SERVICE = "generativelanguage.googleapis.com"
SCOPE = "https://www.googleapis.com/auth/cloud-platform.read-only"
MONITOR_SCOPE = "https://www.googleapis.com/auth/monitoring.read"


def _pages(client: httpx.Client, url: str, params: dict[str, str], field: str) -> list[dict]:
    result = []
    token = ""
    for _ in range(50):
        response = client.get(url, params={**params, **({"pageToken": token} if token else {})})
        if response.status_code in (401, 403):
            raise AppError(
                "GEMINI_QUOTA_PERMISSION",
                "Google từ chối quyền đọc hạn mức. Kiểm tra xác thực, quyền IAM và các API Cloud đã bật.",
                502,
            )
        response.raise_for_status()
        body = response.json()
        if not isinstance(body, dict) or not isinstance(body.get(field, []), list):
            raise TypeError("Invalid Google response")
        items = body.get(field, [])
        if not all(isinstance(item, dict) for item in items):
            raise TypeError("Invalid Google response")
        result.extend(items)
        token = body.get("nextPageToken", "")
        if not isinstance(token, str):
            raise TypeError("Invalid Google page token")
        if not token:
            return result
    raise AppError("GEMINI_QUOTA_PAGINATION", "Google trả quá nhiều trang hạn mức; hãy thử lại.", 502)


def gemini_quota(project_id: str) -> dict:
    try:
        credentials, detected_project = google.auth.default(scopes=[SCOPE, MONITOR_SCOPE])
        project = project_id.strip() or detected_project
        if not project:
            raise AppError("GEMINI_QUOTA_PROJECT", "Hãy đặt GEMINI_QUOTA_PROJECT_ID trong backend/.env.", 422)
        if not re.fullmatch(r"[a-z][a-z0-9-]{4,28}[a-z0-9]", project):
            raise AppError("GEMINI_QUOTA_PROJECT", "GEMINI_QUOTA_PROJECT_ID không hợp lệ.", 422)
        credentials.refresh(GoogleAuthRequest())
        headers: dict[str, str] = {}
        credentials.apply(headers)
        now = datetime.now(UTC)
        with httpx.Client(headers=headers, timeout=20) as client:
            metrics = _pages(
                client, f"https://serviceusage.googleapis.com/v1beta1/projects/{project}/services/{SERVICE}"
                "/consumerQuotaMetrics", {"view": "FULL", "pageSize": "100"}, "metrics",
            )
            samples = _pages(
                client, f"https://monitoring.googleapis.com/v3/projects/{project}/timeSeries",
                {
                    "filter": 'metric.type = "serviceruntime.googleapis.com/quota/ratev2/net_usage" '
                    f'AND resource.type = "consumer_quota" AND resource.labels.service = "{SERVICE}"',
                    "interval.startTime": (now - timedelta(hours=1)).isoformat(),
                    "interval.endTime": now.isoformat(),
                    "view": "FULL",
                    "pageSize": "10000",
                },
                "timeSeries",
            )
        return _normalize(project, metrics, samples)
    except (DefaultCredentialsError, RefreshError, TransportError) as e:
        raise AppError(
            "GEMINI_QUOTA_AUTH",
            "Chưa xác thực Google Cloud hoặc phiên đăng nhập đã hết hạn. Xem hướng dẫn thiết lập hạn mức Gemini.",
            503,
        ) from e
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError) as e:
        raise AppError("GEMINI_QUOTA_ERROR", "Không đọc được hạn mức từ Google Cloud. Hãy thử lại.", 502) from e


def _normalize(project: str, metrics: list[dict], samples: list[dict]) -> dict:
    limits = []
    for metric in metrics:
        for limit in metric.get("consumerQuotaLimits", []):
            for bucket in limit.get("quotaBuckets", []):
                limits.append({
                    "metric": metric.get("metric", ""),
                    "name": metric.get("displayName") or metric.get("metric", ""),
                    "unit": limit.get("unit", ""),
                    "dimensions": bucket.get("dimensions", {}),
                    "value": bucket.get("effectiveLimit"),
                })
    latest = {}
    for series in samples:
        points = series.get("points", [])
        if not points:
            continue
        point = points[0]
        labels = series.get("metric", {}).get("labels", {})
        resource = series.get("resource", {}).get("labels", {})
        sample = {
            "labels": labels,
            "location": resource.get("location", ""),
            "value": point.get("value", {}).get("int64Value"),
            "time": point.get("interval", {}).get("endTime"),
        }
        key = (tuple(sorted(labels.items())), tuple(sorted(resource.items())))
        if key not in latest:
            latest[key] = sample
    return {"project": project, "limits": limits, "usage": list(latest.values())}
