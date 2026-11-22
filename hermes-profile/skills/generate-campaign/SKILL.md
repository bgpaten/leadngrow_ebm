---
name: generate-campaign
description: "Generate campaign strategy (acquisition/bonding/reactivation) based on trigger and data"
version: 1.0.0
author: Lead n Grow Team
tags: [campaign, strategy, generation, marketing, reasoning]
---

# Generate Campaign Skill

Creates marketing campaign strategy from analyzed data. Determines campaign type, schedule, theme, and initial creative concept.

## Tool: `generate_campaign`

```yaml
name: generate_campaign
description: Generate marketing campaign strategy from trigger and data
parameters:
  type: object
  properties:
    trigger_type:
      type: string
      enum: ["time", "inventory", "data_inflow"]
      description: What triggered this campaign
    trigger_detail:
      type: object
      description: Trigger-specific context
    data_summary:
      type: object
      description: Aggregated insights from Stage 1-2
    business_goal:
      type: string
      enum: ["acquisition", "bonding", "reactivation"]
      description: Primary campaign objective
    schedule_type:
      type: string
      enum: ["annual", "incidental"]
      description: Annual calendar or one-off incidental
    calendar_context:
      type: object
      description: Upcoming holidays, paydays, events
  required: ["trigger_type", "data_summary", "business_goal", "schedule_type"]
```

## Campaign Strategy Output

```json
{
  "campaign_id": "CAMP-20261120-A1B",
  "trigger": {"type": "inventory", "detail": "23 slow-moving items, 67 days avg idle"},
  "business_goal": "reactivation",
  "schedule_type": "incidental",
  "strategy": {
    "name": "Bungkus Kenangan - Reaktivasi Pelanggan Lama",
    "theme": "nostalgia",
    "tagline": "Rasa yang Terkenang, Kembali ke Meja Anda",
    "target_audience": "Pelanggan tidak transaksi > 90 hari",
    "key_message": "Menu favorit Anda kembali dengan harga spesial",
    "channels": ["instagram", "facebook", "tiktok", "whatsapp", "gofood"],
    "duration_days": 14,
    "start_date": "2026-11-25",
    "end_date": "2026-12-08"
  },
  "creative_concept": {
    "visual_direction": "Warm tones, handwritten fonts, food close-ups with memory captions",
    "asset_types": ["hero_banner", "carousel_instagram", "story_video", "whatsapp_flyer", "gofood_banner"],
    "copy_angles": [
      "Ingin lagi nasi goreng paksu? Kembali sekarang, diskon 25%",
      "Es teh manis yang bikin ketagihan, hadir lagi buat kamu"
    ]
  },
  "financial_params": {
    "max_discount_pct": 30,
    "target_margin_pct": 20,
    "projected_items": 18,
    "estimated_budget": 5000000
  },
  "approval_required": true,
  "next_stage": "calc_margin"
}
```

## Implementation

```python
# ~/.hermes/profiles/leadngrow/skills/generate-campaign/generate_campaign.py
import json
import uuid
from datetime import datetime, timedelta
from typing import Dict, Any, List, Optional

# Campaign templates by goal
CAMPAIGN_TEMPLATES = {
    "acquisition": {
        "themes": ["new_customer_welcome", "first_order_deal", "referral_bonus"],
        "taglines": ["Mulai Petualangan Rasa Baru", "Pertama Kali? Dapat Diskon Spesial", "Ajarkan Teman, Dapat Hadiah"],
        "channels": ["instagram", "facebook", "tiktok", "gofood", "shopeefood"],
        "typical_duration": 30
    },
    "bonding": {
        "themes": ["loyalty_reward", "member_exclusive", "anniversary"],
        "taglines": ["Untuk Kesetiaan Anda", "Khusus Member: Lebih Banyak, Lebih Hemat", "Tahun Ini Lebih Istimewa Bersama Kami"],
        "channels": ["whatsapp", "email", "app_push", "instagram"],
        "typical_duration": 21
    },
    "reactivation": {
        "themes": ["nostalgia", "we_miss_you", "comeback_deal"],
        "taglines": ["Rasa yang Terkenang, Kembali ke Meja Anda", "Kami Rindu, Kamu Pun Pasti Rindu", "Kembali Nikmati Favoritmu"],
        "channels": ["whatsapp", "instagram", "facebook", "gofood", "sms"],
        "typical_duration": 14
    }
}

INDONESIAN_HOLIDAYS_2026 = [
    {"date": "2026-01-01", "name": "Tahun Baru Masehi"},
    {"date": "2026-02-17", "name": "Imlek"},
    {"date": "2026-03-20", "name": "Hari Raya Nyepi"},
    {"date": "2026-03-31", "name": "Idul Fitri 1447 H (perkiraan)"},
    {"date": "2026-04-01", "name": "Idul Fitri 1447 H (perkiraan)"},
    {"date": "2026-05-01", "name": "Hari Buruh Internasional"},
    {"date": "2026-05-14", "name": "Kenaikan Isa Almasih"},
    {"date": "2026-05-23", "name": "Waisak 2570"},
    {"date": "2026-06-01", "name": "Hari Lahir Pancasila"},
    {"date": "2026-06-27", "name": "Idul Adha 1447 H (perkiraan)"},
    {"date": "2026-07-17", "name": "Tahun Baru Islam 1448 H (perkiraan)"},
    {"date": "2026-08-17", "name": "Hari Kemerdekaan RI"},
    {"date": "2026-09-05", "name": "Maulid Nabi Muhammad 1448 H (perkiraan)"},
    {"date": "2026-12-25", "name": "Hari Natal"},
]

PAYDAY_DATES = [f"2026-{m:02d}-{d:02d}" for m in range(1,13) for d in [25, 26]]  # 25-26 each month

def get_upcoming_events(from_date: str, days_ahead: int = 60) -> List[Dict]:
    target = datetime.fromisoformat(from_date)
    end = target + timedelta(days=days_ahead)
    events = []
    for h in INDONESIAN_HOLIDAYS_2026:
        d = datetime.fromisoformat(h["date"])
        if target <= d <= end:
            events.append({"date": h["date"], "name": h["name"], "type": "holiday"})
    for pd in PAYDAY_DATES:
        d = datetime.fromisoformat(pd)
        if target <= d <= end:
            events.append({"date": pd, "name": "Gajian", "type": "payday"})
    return sorted(events, key=lambda x: x["date"])

def generate_campaign(
    trigger_type: str,
    trigger_detail: Dict,
    data_summary: Dict,
    business_goal: str,
    schedule_type: str,
    calendar_context: Optional[Dict] = None
) -> Dict[str, Any]:
    
    template = CAMPAIGN_TEMPLATES[business_goal]
    campaign_id = f"CAMP-{datetime.now().strftime('%Y%m%d')}-{str(uuid.uuid4())[:3].upper()}"
    
    # Determine dates
    if schedule_type == "annual":
        # Annual: align with nearest holiday/payday
        events = get_upcoming_events(datetime.now().isoformat()[:10], 90)
        start_date = events[0]["date"] if events else (datetime.now() + timedelta(days=7)).isoformat()[:10]
    else:
        # Incidental: start soon
        start_date = (datetime.now() + timedelta(days=3)).isoformat()[:10]
    
    duration = template["typical_duration"]
    end_date = (datetime.fromisoformat(start_date) + timedelta(days=duration)).isoformat()[:10]
    
    # Pick theme based on trigger
    theme = template["themes"][0]
    if trigger_type == "time":
        events = get_upcoming_events(start_date, duration)
        if any(e["type"] == "holiday" for e in events):
            theme = "holiday_special"
    
    # Build strategy
    strategy = {
        "name": f"{template['themes'][0].replace('_', ' ').title()} - {business_goal.title()}",
        "theme": theme,
        "tagline": template["taglines"][0],
        "target_audience": {
            "acquisition": "Pelanggan baru & calon pelanggan area sekitar",
            "bonding": "Pelanggan aktif & member loyalty",
            "reactivation": "Pelanggan tidak transaksi > 90 hari"
        }[business_goal],
        "key_message": f"Menu favorit Anda kembali dengan harga spesial" if business_goal == "reactivation" else "Nikmati promo eksklusif hari ini",
        "channels": template["channels"],
        "duration_days": duration,
        "start_date": start_date,
        "end_date": end_date
    }
    
    # Creative concept
    slow_moving = data_summary.get("slow_moving_items", [])
    top_items = [f"{i.get('name', i.get('sku'))}" for i in slow_moving[:3]]
    
    creative = {
        "visual_direction": "Warm tones, handwritten fonts, food close-ups with memory captions" if business_goal == "reactivation" else "Bright, energetic, lifestyle shots with clear promo badges",
        "asset_types": ["hero_banner", "carousel_instagram", "story_video", "whatsapp_flyer", "gofood_banner"],
        "copy_angles": [
            f"Ingin lagi {top_items[0]}? Kembali sekarang, diskon 25%" if top_items else "Menu favorit kembali dengan harga spesial",
            f"{top_items[1]} yang bikin ketagihan, hadir lagi buat kamu" if len(top_items) > 1 else "Promo terbatas, jangan sampai kelewatan"
        ]
    }
    
    # Financial params from data
    total_stock_value = data_summary.get("total_idle_value", 0)
    item_count = data_summary.get("slow_moving_count", len(slow_moving))
    
    return {
        "campaign_id": campaign_id,
        "trigger": {"type": trigger_type, "detail": trigger_detail},
        "business_goal": business_goal,
        "schedule_type": schedule_type,
        "strategy": strategy,
        "creative_concept": creative,
        "financial_params": {
            "max_discount_pct": 30,
            "target_margin_pct": 20,
            "projected_items": item_count,
            "estimated_budget": round(total_stock_value * 0.15)  # 15% of stock value as promo budget
        },
        "approval_required": True,
        "next_stage": "calc_margin",
        "calendar_events": get_upcoming_events(start_date, duration + 7)
    }

def main(args: Dict[str, Any]) -> Dict[str, Any]:
    return generate_campaign(
        trigger_type=args["trigger_type"],
        trigger_detail=args.get("trigger_detail", {}),
        data_summary=args["data_summary"],
        business_goal=args["business_goal"],
        schedule_type=args["schedule_type"],
        calendar_context=args.get("calendar_context")
    )

if __name__ == "__main__":
    import sys
    print(json.dumps(main(json.loads(sys.argv[1]))))
```