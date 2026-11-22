---
name: approval-gate
description: "Human-in-the-loop approval gate (Stage 6): pause workflow, present card, handle approve/revise/reject"
version: 1.0.0
author: Lead n Grow Team
tags: [approval, human-in-loop, workflow, stage6, gate]
---

# Approval Gate Skill

Implements Stage 6: Human-in-the-Loop Approval Gate. Pauses agent workflow, presents campaign card for leader approval, routes based on decision.

## Tool: `approval_gate`

```yaml
name: approval_gate
description: Present campaign for human approval and route workflow
parameters:
  type: object
  properties:
    campaign_id:
      type: string
    action:
      type: string
      enum: ["present", "approve", "revise", "reject", "status"]
      description: "present=create gate, approve/revise/reject=decision, status=check"
    summary:
      type: object
      description: Campaign summary for presentation (required for 'present')
    notes:
      type: string
      description: Revision notes (required for 'revise')
    decided_by:
      type: string
      description: Leader identifier
  required: ["campaign_id", "action"]
```

## Campaign Card Schema (for frontend)

```json
{
  "campaign_id": "CAMP-20261120-A1B",
  "status": "PENDING_APPROVAL",
  "stage": 6,
  "created_at": "2026-11-20T10:15:00Z",
  "trigger": {"type": "inventory", "detail": "23 slow-moving items detected"},
  "business_goal": "reactivation",
  "schedule_type": "incidental",
  "data_sources": [
    {"type": "api", "name": "WMS API - Slow Moving Stock"},
    {"type": "upload", "name": "stok_oktober.xlsx"}
  ],
  "financial_summary": {
    "items_count": 18,
    "total_stock_value": 18500000,
    "projected_revenue": 22400000,
    "projected_net_margin_pct": 17.4,
    "target_margin_pct": 20,
    "max_discount_pct": 25,
    "avg_discount_pct": 18.2
  },
  "items_preview": [
    {"sku": "SKU001", "name": "Nasi Goreng Spesial", "stock": 245, "discount_pct": 25, "final_price": 18750},
    {"sku": "SKU002", "name": "Es Teh Manis", "stock": 500, "discount_pct": 15, "final_price": 4250}
  ],
  "visual_preview": {
    "concept": "Bungkus Kenangan - Promo Reaktivasi Pelanggan Lama",
    "theme": "nostalgia",
    "draft_assets": ["flyer_draft_1.png", "social_media_draft_1.png"]
  },
  "actions": {
    "approve": {"label": "Setujui & TTD", "next_stage": 7, "description": "Lanjut ke generasi desain final & publikasi otomatis"},
    "revise": {"label": "Minta Revisi", "next_stage": 3, "description": "Kembali ke tahap strategi & kalkulasi ulang"},
    "reject": {"label": "Tolak", "next_stage": null, "description": "Arsipkan kampanye, hentikan alur kerja"}
  }
}
```

## Implementation

```python
# ~/.hermes/profiles/leadngrow/skills/approval-gate/approval_gate.py
import json
import uuid
from datetime import datetime
from typing import Dict, Any, Optional
from pathlib import Path

SKILL_DIR = Path(__file__).parent
STATE_FILE = SKILL_DIR / "approval_state.json"

def load_state() -> Dict[str, Any]:
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text())
    return {"gates": {}}

def save_state(state: Dict[str, Any]):
    STATE_FILE.write_text(json.dumps(state, indent=2))

def approval_gate(
    campaign_id: str,
    action: str,
    summary: Optional[Dict] = None,
    notes: Optional[str] = None,
    decided_by: Optional[str] = None
) -> Dict[str, Any]:
    
    state = load_state()
    
    if action == "present":
        if not summary:
            return {"error": "summary required for 'present' action"}
        
        gate = {
            "campaign_id": campaign_id,
            "status": "PENDING_APPROVAL",
            "stage": 6,
            "created_at": datetime.now().isoformat(),
            "summary": summary,
            "decided_by": None,
            "decided_at": None,
            "decision": None,
            "notes": None,
            "next_stage": None
        }
        state["gates"][campaign_id] = gate
        save_state(state)
        
        # Build card for frontend
        card = build_approval_card(gate)
        return {"gate": gate, "card": card, "message": "Campaign presented for approval"}
    
    elif action == "status":
        gate = state["gates"].get(campaign_id)
        if not gate:
            return {"error": f"Campaign {campaign_id} not found in approval gate"}
        return {"gate": gate, "card": build_approval_card(gate)}
    
    # Decision actions
    gate = state["gates"].get(campaign_id)
    if not gate:
        return {"error": f"Campaign {campaign_id} not in approval gate"}
    
    if gate["status"] != "PENDING_APPROVAL":
        return {"error": f"Campaign already {gate['decision'].lower()}"}
    
    if action == "approve":
        gate["status"] = "APPROVED"
        gate["decision"] = "APPROVED"
        gate["next_stage"] = 7
        gate["decided_by"] = decided_by or "leader"
        gate["decided_at"] = datetime.now().isoformat()
    
    elif action == "revise":
        if not notes:
            return {"error": "notes required for 'revise' action"}
        gate["status"] = "REVISION_REQUESTED"
        gate["decision"] = "REVISE"
        gate["next_stage"] = 3  # back to Stage 3: Analysis & Program
        gate["decided_by"] = decided_by or "leader"
        gate["decided_at"] = datetime.now().isoformat()
        gate["notes"] = notes
    
    elif action == "reject":
        gate["status"] = "REJECTED"
        gate["decision"] = "REJECTED"
        gate["next_stage"] = None
        gate["decided_by"] = decided_by or "leader"
        gate["decided_at"] = datetime.now().isoformat()
        gate["notes"] = notes or ""
    
    else:
        return {"error": f"Invalid action: {action}"}
    
    save_state(state)
    return {"gate": gate, "card": build_approval_card(gate), "message": f"Campaign {gate['decision'].lower()}"}

def build_approval_card(gate: Dict) -> Dict[str, Any]:
    """Build frontend-ready card from gate state"""
    summary = gate.get("summary", {})
    financial = summary.get("financial_projection", {})
    recommended = summary.get("recommended_discounts", [])
    
    return {
        "campaign_id": gate["campaign_id"],
        "status": gate["status"],
        "stage": gate["stage"],
        "created_at": gate["created_at"],
        "trigger": summary.get("trigger", {}),
        "business_goal": summary.get("business_goal", ""),
        "schedule_type": summary.get("schedule_type", ""),
        "data_sources": summary.get("data_sources", []),
        "financial_summary": {
            "items_count": summary.get("items_approved", 0),
            "total_stock_value": financial.get("total_stock_value", 0),
            "projected_revenue": financial.get("projected_revenue", 0),
            "projected_net_margin_pct": financial.get("projected_net_margin_pct", 0),
            "target_margin_pct": financial.get("target_margin_pct", 20),
            "max_discount_pct": max((r["recommended_discount_pct"] for r in recommended), default=0),
            "avg_discount_pct": sum(r["recommended_discount_pct"] for r in recommended) / len(recommended) if recommended else 0
        },
        "items_preview": [
            {"sku": r["sku"], "name": r["name"], "stock": 0, "discount_pct": r["recommended_discount_pct"], "final_price": r["final_price"]}
            for r in recommended[:10]
        ],
        "visual_preview": summary.get("visual_preview", {}),
        "actions": {
            "approve": {"label": "Setujui & TTD", "next_stage": 7, "description": "Lanjut ke generasi desain final & publikasi otomatis"},
            "revise": {"label": "Minta Revisi", "next_stage": 3, "description": "Kembali ke tahap strategi & kalkulasi ulang"},
            "reject": {"label": "Tolak", "next_stage": None, "description": "Arsipkan kampanye, hentikan alur kerja"}
        } if gate["status"] == "PENDING_APPROVAL" else None,
        "decision_info": {
            "decided_by": gate.get("decided_by"),
            "decided_at": gate.get("decided_at"),
            "decision": gate.get("decision"),
            "notes": gate.get("notes")
        } if gate["status"] != "PENDING_APPROVAL" else None
    }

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
```