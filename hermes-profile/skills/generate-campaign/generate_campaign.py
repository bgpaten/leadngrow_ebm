import json
import uuid
from datetime import datetime
from typing import Dict, Any, Optional, List

def generate_campaign(
    trigger_type: str,
    trigger_detail: Dict[str, Any],
    data_summary: Dict[str, Any],
    business_goal: str,
    schedule_type: str,
    calendar_context: Optional[Dict] = None
) -> Dict[str, Any]:
    
    campaign_id = f"CAMP-{datetime.now().strftime('%Y%m%d')}-{str(uuid.uuid4())[:4].upper()}"
    
    strategy_templates = {
        "acquisition": {
            "headline": "Akuisisi Pelanggan Baru",
            "channels": ["social_media", "marketplace", "influencer"],
            "key_message": "Coba sekarang, nikmati promo spesial!",
            "cta": "Beli Sekarang"
        },
        "bonding": {
            "headline": "Bonding & Loyalitas Pelanggan",
            "channels": ["whatsapp", "email", "app_notification"],
            "key_message": "Terima kasih sudah setia! Dapatkan reward eksklusif.",
            "cta": "Klaim Hadiah"
        },
        "reactivation": {
            "headline": "Reaktivasi Pelanggan Tidak Aktif",
            "channels": ["sms", "whatsapp", "retargeting_ads"],
            "key_message": "Kami rindu kamu! Kembali dan dapatkan diskon welcome back.",
            "cta": "Kembali Belanja"
        }
    }
    
    template = strategy_templates.get(business_goal, strategy_templates["acquisition"])
    
    recommended_actions = []
    
    if trigger_type == "time":
        recommended_actions.append({
            "action": "schedule_post",
            "timing": trigger_detail.get("schedule", "optimal"),
            "platform": template["channels"][0],
            "content_theme": template["headline"]
        })
    elif trigger_type == "inventory":
        recommended_actions.append({
            "action": "create_flash_sale",
            "duration_hours": trigger_detail.get("duration", 24),
            "discount_pct": min(trigger_detail.get("max_discount", 25), 30),
            "items": data_summary.get("slow_moving_items", [])[:10]
        })
    elif trigger_type == "data_inflow":
        recommended_actions.append({
            "action": "launch_campaign",
            "based_on": trigger_detail.get("source", "new_data"),
            "target_segment": data_summary.get("target_segment", "all")
        })
    
    return {
        "campaign_id": campaign_id,
        "trigger_type": trigger_type,
        "business_goal": business_goal,
        "strategy": template,
        "recommended_actions": recommended_actions,
        "schedule_type": schedule_type,
        "calendar_context": calendar_context or {},
        "created_at": datetime.now().isoformat(),
        "status": "draft",
        "next_stage": "approval_gate"
    }

def main(args: Dict[str, Any]) -> Dict[str, Any]:
    return generate_campaign(
        trigger_type=args["trigger_type"],
        trigger_detail=args["trigger_detail"],
        data_summary=args["data_summary"],
        business_goal=args["business_goal"],
        schedule_type=args["schedule_type"],
        calendar_context=args.get("calendar_context")
    )

if __name__ == "__main__":
    import sys
    print(json.dumps(main(json.loads(sys.argv[1]))))
