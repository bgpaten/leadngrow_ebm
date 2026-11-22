import json
from datetime import datetime
from typing import Dict, Any, Optional, List

def pdca_metrics(
    campaign_id: str,
    actuals: Dict[str, Any],
    plan: Optional[Dict] = None,
    action: str = "calculate"
) -> Dict[str, Any]:
    
    if action == "calculate":
        plan = plan or {}
        
        views_actual = actuals.get("views", 0)
        views_plan = plan.get("views", 1)
        engagement_actual = actuals.get("engagement", 0)
        engagement_plan = plan.get("engagement", 1)
        conversions_actual = actuals.get("conversions", 0)
        conversions_plan = plan.get("conversions", 1)
        revenue_actual = actuals.get("revenue", 0)
        revenue_plan = plan.get("revenue", 1)
        
        metrics = {
            "campaign_id": campaign_id,
            "views": {"actual": views_actual, "plan": views_plan, "achievement_pct": round(views_actual / views_plan * 100, 1) if views_plan else 0},
            "engagement": {"actual": engagement_actual, "plan": engagement_plan, "achievement_pct": round(engagement_actual / engagement_plan * 100, 1) if engagement_plan else 0},
            "conversions": {"actual": conversions_actual, "plan": conversions_plan, "achievement_pct": round(conversions_actual / conversions_plan * 100, 1) if conversions_plan else 0},
            "revenue": {"actual": revenue_actual, "plan": revenue_plan, "achievement_pct": round(revenue_actual / revenue_plan * 100, 1) if revenue_plan else 0},
            "calculated_at": datetime.now().isoformat()
        }
        
        overall = sum(m["achievement_pct"] for m in metrics.values() if isinstance(m, dict) and "achievement_pct" in m) / 4
        metrics["overall_achievement_pct"] = round(overall, 1)
        metrics["status"] = "on_track" if overall >= 90 else "at_risk" if overall >= 70 else "off_track"
        
        return metrics
    
    return {"error": f"Unknown action: {action}"}

def main(args: Dict[str, Any]) -> Dict[str, Any]:
    return pdca_metrics(
        campaign_id=args["campaign_id"],
        actuals=args["actuals"],
        plan=args.get("plan"),
        action=args.get("action", "calculate")
    )

if __name__ == "__main__":
    import sys
    print(json.dumps(main(json.loads(sys.argv[1]))))
