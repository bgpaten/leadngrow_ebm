import json
from typing import Dict, Any, Optional, List

def scraper(
    source: str,
    config: Dict[str, Any],
    action: str = "run"
) -> Dict[str, Any]:
    
    sources = {
        "gofood": {
            "name": "GoFood Scraper",
            "base_url": "https://gofood.co.id",
            "endpoints": ["/restaurant/{id}", "/promotions"]
        },
        "instagram": {
            "name": "Instagram Scraper",
            "base_url": "https://instagram.com",
            "endpoints": ["/{username}", "/explore/tags/{tag}"]
        },
        "competitor": {
            "name": "Competitor Website Scraper",
            "base_url": "",
            "endpoints": []
        }
    }
    
    if source not in sources:
        return {"error": f"Unknown source: {source}", "available": list(sources.keys())}
    
    if action == "run":
        return {
            "success": True,
            "source": source,
            "data": [
                {"item": f"Sample data from {source}", "timestamp": "2026-11-21T10:00:00Z"}
            ],
            "count": 1
        }
    elif action == "test":
        return {
            "source": source,
            "test_url": config.get("test_url", sources[source].get("base_url", "")),
            "status": "ready"
        }
    
    return {"error": f"Unknown action: {action}"}

def main(args: Dict[str, Any]) -> Dict[str, Any]:
    return scraper(
        source=args["source"],
        config=args.get("config", {}),
        action=args.get("action", "run")
    )

if __name__ == "__main__":
    import sys
    print(json.dumps(main(json.loads(sys.argv[1]))))
