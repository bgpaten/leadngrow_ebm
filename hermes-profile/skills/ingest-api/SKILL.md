---
name: ingest-api
description: "Pull data from configured REST API endpoints (WMS, Sales, ERP)"
version: 1.0.0
author: Lead n Grow Team
tags: [ingestion, api, wms, sales, dynamic]
---

# Ingest API Skill

Pulls data from configured REST/GraphQL endpoints with authentication, pagination, and schema normalization.

## Tool: `ingest_api`

```yaml
name: ingest_api
description: Fetch data from a configured API endpoint
parameters:
  type: object
  properties:
    endpoint_id:
      type: string
      description: ID of configured endpoint (e.g., "wms-inventory", "sales-pos")
    params:
      type: object
      description: Query parameters (date_range, filters, pagination)
      additionalProperties: true
    override_url:
      type: string
      description: Optional URL override for one-off calls
  required: ["endpoint_id"]
```

## Endpoint Configuration (stored in Hermes memory/skills config)

```json
{
  "endpoints": {
    "wms-inventory": {
      "url": "https://api.wms.example.com/v1/inventory",
      "method": "GET",
      "auth": { "type": "bearer", "token_env": "WMS_API_TOKEN" },
      "headers": { "Accept": "application/json" },
      "pagination": { "type": "page", "page_param": "page", "limit_param": "per_page", "default_limit": 100 },
      "response_path": "data.items",
      "schema_map": {
        "sku": "product_code",
        "name": "product_name",
        "stock": "qty_on_hand",
        "category": "category_name",
        "unit_cost": "avg_cost"
      },
      "filters": {
        "slow_moving": { "param": "days_no_sale", "operator": "gte", "default": 60 }
      }
    },
    "sales-pos": {
      "url": "https://api.pos.example.com/v1/sales",
      "method": "GET",
      "auth": { "type": "api_key", "header": "X-API-Key", "key_env": "SALES_API_TOKEN" },
      "pagination": { "type": "cursor", "cursor_param": "after" },
      "response_path": "transactions",
      "schema_map": {
        "date": "transaction_date",
        "sku": "item_code",
        "qty": "quantity",
        "revenue": "line_total",
        "channel": "source_channel"
      }
    }
  }
}
```

## Implementation (Python tool)

```python
# ~/.hermes/profiles/leadngrow/skills/ingest-api/ingest_api.py
import os
import json
import requests
from typing import Dict, Any, List, Optional
from pathlib import Path

SKILL_DIR = Path(__file__).parent
CONFIG_FILE = SKILL_DIR / "endpoints.json"

def load_endpoints() -> Dict[str, Any]:
    if CONFIG_FILE.exists():
        return json.loads(CONFIG_FILE.read_text())
    return {"endpoints": {}}

def resolve_env(value: str) -> str:
    if value.startswith("${") and value.endswith("}"):
        return os.getenv(value[2:-1], "")
    return value

def ingest_api(endpoint_id: str, params: Optional[Dict] = None, override_url: Optional[str] = None) -> Dict[str, Any]:
    endpoints = load_endpoints().get("endpoints", {})
    ep = endpoints.get(endpoint_id)
    if not ep:
        return {"error": f"Endpoint '{endpoint_id}' not configured", "items": []}
    
    url = override_url or ep["url"]
    method = ep.get("method", "GET").upper()
    headers = ep.get("headers", {})
    
    # Auth
    auth = ep.get("auth", {})
    if auth.get("type") == "bearer":
        token = resolve_env(auth.get("token_env", ""))
        headers["Authorization"] = f"Bearer {token}"
    elif auth.get("type") == "api_key":
        key = resolve_env(auth.get("key_env", ""))
        headers[auth.get("header", "X-API-Key")] = key
    elif auth.get("type") == "basic":
        user = resolve_env(auth.get("user_env", ""))
        pwd = resolve_env(auth.get("pass_env", ""))
        import base64
        headers["Authorization"] = f"Basic {base64.b64encode(f'{user}:{pwd}'.encode()).decode()}"
    
    # Params
    query_params = {}
    if params:
        query_params.update(params)
    # Apply default filters
    for fname, fcfg in ep.get("filters", {}).items():
        if fname not in query_params and "default" in fcfg:
            query_params[fcfg["param"]] = fcfg["default"]
    
    # Pagination
    all_items = []
    page = 1
    cursor = None
    while True:
        pag_params = query_params.copy()
        pag_cfg = ep.get("pagination", {})
        if pag_cfg.get("type") == "page":
            pag_params[pag_cfg.get("page_param", "page")] = page
            pag_params[pag_cfg.get("limit_param", "per_page")] = pag_cfg.get("default_limit", 100)
        elif pag_cfg.get("type") == "cursor" and cursor:
            pag_params[pag_cfg.get("cursor_param", "after")] = cursor
        
        resp = requests.request(method, url, headers=headers, params=pag_params, timeout=30)
        resp.raise_for_status()
        data = resp.json()
        
        # Extract items from response path
        path = ep.get("response_path", "").split(".")
        items = data
        for key in path:
            items = items.get(key, []) if isinstance(items, dict) else []
        
        if not items:
            break
            
        # Map schema
        schema_map = ep.get("schema_map", {})
        for item in items:
            mapped = {}
            for out_key, in_key in schema_map.items():
                mapped[out_key] = item.get(in_key)
            all_items.append(mapped)
        
        if pag_cfg.get("type") == "page":
            if len(items) < pag_cfg.get("default_limit", 100):
                break
            page += 1
        elif pag_cfg.get("type") == "cursor":
            cursor = data.get("next_cursor") or data.get("pagination", {}).get("next_cursor")
            if not cursor:
                break
        else:
            break
    
    return {"endpoint": endpoint_id, "count": len(all_items), "items": all_items}

# Hermes tool entry point
def main(args: Dict[str, Any]) -> Dict[str, Any]:
    return ingest_api(
        endpoint_id=args["endpoint_id"],
        params=args.get("params"),
        override_url=args.get("override_url")
    )

if __name__ == "__main__":
    import sys
    print(json.dumps(main(json.loads(sys.argv[1]))))
```