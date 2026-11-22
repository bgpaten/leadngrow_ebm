import os
import json
import requests
from typing import Dict, Any, Optional, List

def ingest_api(endpoint_id: str, params: Optional[Dict] = None, override_url: Optional[str] = None) -> Dict[str, Any]:
    """Fetch data from a configured API endpoint"""
    
    endpoints = {
        "wms-inventory": {
            "url": os.getenv("WMS_API_URL", "https://api.wms.example.com/v1/inventory"),
            "method": "GET",
            "auth": {"type": "bearer", "token_env": "WMS_API_TOKEN"},
            "headers": {"Accept": "application/json"},
            "pagination": {"type": "page", "page_param": "page", "limit_param": "per_page", "default_limit": 100},
            "response_path": "data.items",
            "schema_map": {
                "sku": "product_code",
                "name": "product_name",
                "stock": "qty_on_hand",
                "category": "category_name",
                "unit_cost": "avg_cost"
            },
            "filters": {
                "slow_moving": {"param": "days_no_sale", "operator": "gte", "default": 60}
            }
        },
        "sales-pos": {
            "url": os.getenv("SALES_API_URL", "https://api.pos.example.com/v1/sales"),
            "method": "GET",
            "auth": {"type": "api_key", "header": "X-API-Key", "key_env": "SALES_API_TOKEN"},
            "headers": {"Accept": "application/json"},
            "pagination": {"type": "page", "page_param": "page", "limit_param": "per_page", "default_limit": 100},
            "response_path": "data",
            "schema_map": {
                "date": "sale_date",
                "sku": "product_code",
                "qty": "quantity",
                "revenue": "total_amount",
                "channel": "channel"
            }
        },
        "gofood": {
            "url": os.getenv("GOFOOD_API_URL", "https://api.gofood.co.id/v1/orders"),
            "method": "GET",
            "auth": {"type": "api_key", "header": "Authorization", "key_env": "GOFOOD_API_KEY"},
            "headers": {"Accept": "application/json"},
            "pagination": {"type": "cursor", "cursor_param": "after"},
            "response_path": "orders",
            "schema_map": {
                "order_id": "id",
                "date": "created_at",
                "items": "items",
                "total": "total_amount"
            }
        }
    }
    
    if endpoint_id not in endpoints:
        return {"error": f"Unknown endpoint: {endpoint_id}", "available": list(endpoints.keys())}
    
    ep = endpoints[endpoint_id]
    url = override_url or ep["url"]
    
    headers = dict(ep.get("headers", {}))
    
    auth = ep.get("auth", {})
    if auth.get("type") == "bearer":
        token = os.getenv(auth["token_env"], "")
        headers["Authorization"] = f"Bearer {token}"
    elif auth.get("type") == "api_key":
        key = os.getenv(auth["key_env"], "")
        headers[auth["header"]] = key
    
    query_params = params or {}
    
    if "pagination" in ep:
        pag = ep["pagination"]
        if pag.get("type") == "page":
            page = query_params.get(pag["page_param"], 1)
            limit = query_params.get(pag["limit_param"], pag.get("default_limit", 100))
            query_params[pag["page_param"]] = page
            query_params[pag["limit_param"]] = limit
    
    try:
        response = requests.request(
            method=ep["method"],
            url=url,
            headers=headers,
            params=query_params,
            timeout=30
        )
        response.raise_for_status()
        data = response.json()
        
        response_path = ep.get("response_path", "")
        if response_path:
            for key in response_path.split("."):
                data = data.get(key, {})
        
        schema_map = ep.get("schema_map", {})
        if schema_map and isinstance(data, list):
            mapped = []
            for item in data:
                mapped_item = {}
                for out_key, in_key in schema_map.items():
                    if in_key in item:
                        mapped_item[out_key] = item[in_key]
                if mapped_item:
                    mapped.append(mapped_item)
            data = mapped
        
        return {
            "success": True,
            "endpoint": endpoint_id,
            "count": len(data) if isinstance(data, list) else 1,
            "data": data
        }
        
    except requests.exceptions.RequestException as e:
        return {"success": False, "endpoint": endpoint_id, "error": str(e)}

def main(args: Dict[str, Any]) -> Dict[str, Any]:
    return ingest_api(
        endpoint_id=args["endpoint_id"],
        params=args.get("params"),
        override_url=args.get("override_url")
    )

if __name__ == "__main__":
    import sys
    print(json.dumps(main(json.loads(sys.argv[1]))))
