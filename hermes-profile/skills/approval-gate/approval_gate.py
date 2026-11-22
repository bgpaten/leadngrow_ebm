import json
import uuid
from datetime import datetime
from typing import Dict, Any, Optional, List

CAMPAIGN_STORE = {}

def approval_gate(
    campaign_id: str,
    action: str,
    summary: Optional[Dict] = None,
    notes: Optional[str] = None,
    decided_by: Optional[str] = None
) -> Dict[str, Any]:
    
    if action == "present":
        if campaign_id not in CAMPAIGN_STORE:
            CAMPAIGN_STORE[campaign_id] = {
                "campaign_id": campaign_id,
                "status": "pending",
                "summary": summary or {},
                "created_at": datetime.now().isoformat(),
                "history": []
            }
        return CAMPAIGN_STORE[campaign_id]
    
    if campaign_id not in CAMPAIGN_STORE:
        return {"error": f"Campaign {campaign_id} not found"}
    
    campaign = CAMPAIGN_STORE[campaign_id]
    
    if action == "status":
        return campaign
    
    if action in ("approve", "revise", "reject"):
        decision = {
            "action": action,
            "notes": notes,
            "decided_by": decided_by or "system",
            "timestamp": datetime.now().isoformat()
        }
        campaign["history"].append(decision)
        campaign["status"] = action
        campaign["last_decision"] = decision
        return campaign
    
    return {"error": f"Unknown action: {action}"}

def main(args: Dict[str, Any]) -> Dict[str, Any]:
    return approval_gate(
        campaign_id=args["campaign_id"],
        action=args["action"],
        summary=args.get("summary"),
        notes=args.get("notes"),
        decided_by=args.get("decided_by")
    )

if __name__ == "__main__":
    import sys
    print(json.dumps(main(json.loads(sys.argv[1]))))
