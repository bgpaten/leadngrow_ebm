---
name: calc-margin
description: "Calculate promo feasibility: max 30% discount, target 20% net margin"
version: 1.0.0
author: Lead n Grow Team
tags: [financial, margin, promo, feasibility, calculation]
---

# Calculate Margin Skill

Financial feasibility engine for promo campaigns. Enforces business rules: max 30% discount per item, target ~20% net margin.

## Tool: `calc_margin`

```yaml
name: calc_margin
description: Calculate promo financial feasibility
parameters:
  type: object
  properties:
    items:
      type: array
      description: Slow-moving items with cost/stock data
      items:
        type: object
        properties:
          sku: {type: string}
          name: {type: string}
          stock: {type: number}
          unit_cost: {type: number}
          current_price: {type: number}
          days_idle: {type: number}
        required: ["sku", "stock", "unit_cost", "current_price"]
    proposed_discount_pct:
      type: number
      description: Proposed discount percentage (max 30)
      minimum: 0
      maximum: 30
    target_margin_pct:
      type: number
      description: Target net margin percentage (default 20)
      default: 20
    promo_type:
      type: string
      enum: ["discount", "bundle", "buy_x_get_y", "cashback"]
      default: "discount"
    bundle_config:
      type: object
      description: For bundle promos
      properties:
        main_sku: {type: string}
        free_sku: {type: string}
        min_qty: {type: number}
  required: ["items", "proposed_discount_pct"]
```

## Business Rules

1. **Max discount per item: 30%** — hard limit, auto-clamp
2. **Target net margin: 20%** — calculated as `(revenue - cogs) / revenue`
3. **Promo feasibility**: only proceed if projected margin ≥ target after discount
4. **Slow-moving priority**: items with higher `days_idle` get priority for deeper discounts

## Output

```json
{
  "feasible": true,
  "campaign_id": "CAMP-20261120-001",
  "items_analyzed": 23,
  "items_approved": 18,
  "items_rejected": 5,
  "rejections": [
    {"sku": "SKU045", "reason": "Margin would drop to 12% (target 20%)"},
    {"sku": "SKU067", "reason": "Discount would exceed 30% cap"}
  ],
  "financial_projection": {
    "total_stock_value": 18500000,
    "projected_revenue": 22400000,
    "projected_cogs": 18500000,
    "projected_gross_profit": 3900000,
    "projected_net_margin_pct": 17.4,
    "target_margin_pct": 20,
    "margin_gap_pct": -2.6
  },
  "recommended_discounts": [
    {"sku": "SKU001", "name": "Nasi Goreng", "current_price": 25000, "recommended_discount_pct": 25, "final_price": 18750, "projected_margin_pct": 22.2},
    {"sku": "SKU002", "name": "Es Teh", "current_price": 5000, "recommended_discount_pct": 15, "final_price": 4250, "projected_margin_pct": 25.0}
  ],
  "approval_required": true,
  "next_stage": "approval_gate"
}
```

## Implementation

```python
# ~/.hermes/profiles/leadngrow/skills/calc-margin/calc_margin.py
from typing import Dict, Any, List, Optional
from dataclasses import dataclass
import uuid
from datetime import datetime

@dataclass
class Item:
    sku: str
    name: str
    stock: float
    unit_cost: float
    current_price: float
    days_idle: float = 0

def calculate_item_margin(item: Item, discount_pct: float) -> Dict[str, Any]:
    """Calculate margin for single item at given discount"""
    final_price = item.current_price * (1 - discount_pct / 100)
    revenue = final_price * item.stock
    cogs = item.unit_cost * item.stock
    gross_profit = revenue - cogs
    margin_pct = (gross_profit / revenue * 100) if revenue > 0 else 0
    return {
        "sku": item.sku,
        "name": item.name,
        "current_price": item.current_price,
        "discount_pct": round(discount_pct, 1),
        "final_price": round(final_price, 2),
        "stock": item.stock,
        "projected_revenue": round(revenue, 2),
        "projected_cogs": round(cogs, 2),
        "projected_gross_profit": round(gross_profit, 2),
        "projected_margin_pct": round(margin_pct, 1)
    }

def recommend_discount(item: Item, target_margin: float, max_discount: float = 30) -> float:
    """Find max discount that keeps margin >= target"""
    # Binary search for max discount
    low, high = 0, max_discount
    best = 0
    for _ in range(20):  # precision ~0.00003
        mid = (low + high) / 2
        margin = calculate_item_margin(item, mid)["projected_margin_pct"]
        if margin >= target_margin:
            best = mid
            low = mid
        else:
            high = mid
    return round(best, 1)

def calc_margin(
    items: List[Dict[str, Any]],
    proposed_discount_pct: float,
    target_margin_pct: float = 20,
    promo_type: str = "discount",
    bundle_config: Optional[Dict] = None
) -> Dict[str, Any]:
    
    # Clamp discount to max 30%
    proposed_discount_pct = min(proposed_discount_pct, 30)
    
    parsed_items = [
        Item(
            sku=i["sku"],
            name=i.get("name", i["sku"]),
            stock=float(i["stock"]),
            unit_cost=float(i["unit_cost"]),
            current_price=float(i.get("current_price", i["unit_cost"] * 1.5)),  # assume 50% markup if not given
            days_idle=float(i.get("days_idle", 0))
        )
        for i in items
    ]
    
    # Sort by days_idle desc (slowest moving first)
    parsed_items.sort(key=lambda x: x.days_idle, reverse=True)
    
    results = []
    rejections = []
    approved_items = []
    total_revenue = 0
    total_cogs = 0
    
    for item in parsed_items:
        # For now, apply uniform discount; later: per-item optimization
        item_result = calculate_item_margin(item, proposed_discount_pct)
        
        if item_result["projected_margin_pct"] >= target_margin_pct:
            approved_items.append(item_result)
            total_revenue += item_result["projected_revenue"]
            total_cogs += item_result["projected_cogs"]
            results.append({**item_result, "status": "approved"})
        else:
            # Try to find feasible discount for this item
            feasible_disc = recommend_discount(item, target_margin_pct)
            if feasible_disc > 0:
                feasible_result = calculate_item_margin(item, feasible_disc)
                approved_items.append(feasible_result)
                total_revenue += feasible_result["projected_revenue"]
                total_cogs += feasible_result["projected_cogs"]
                results.append({**feasible_result, "status": "approved_adjusted", "original_discount_pct": proposed_discount_pct})
            else:
                rejections.append({
                    "sku": item.sku,
                    "name": item.name,
                    "reason": f"Margin would drop to {item_result['projected_margin_pct']:.1f}% (target {target_margin_pct}%)"
                })
                results.append({**item_result, "status": "rejected"})
    
    projected_margin = ((total_revenue - total_cogs) / total_revenue * 100) if total_revenue > 0 else 0
    total_stock_value = sum(i.unit_cost * i.stock for i in parsed_items)
    
    return {
        "feasible": len(approved_items) > 0,
        "campaign_id": f"CAMP-{datetime.now().strftime('%Y%m%d')}-{str(uuid.uuid4())[:3].upper()}",
        "items_analyzed": len(parsed_items),
        "items_approved": len(approved_items),
        "items_rejected": len(rejections),
        "rejections": rejections,
        "financial_projection": {
            "total_stock_value": round(total_stock_value, 2),
            "projected_revenue": round(total_revenue, 2),
            "projected_cogs": round(total_cogs, 2),
            "projected_gross_profit": round(total_revenue - total_cogs, 2),
            "projected_net_margin_pct": round(projected_margin, 1),
            "target_margin_pct": target_margin_pct,
            "margin_gap_pct": round(projected_margin - target_margin_pct, 1)
        },
        "recommended_discounts": [
            {"sku": r["sku"], "name": r["name"], "current_price": r["current_price"],
             "recommended_discount_pct": r["discount_pct"], "final_price": r["final_price"],
             "projected_margin_pct": r["projected_margin_pct"]}
            for r in approved_items
        ],
        "approval_required": True,
        "next_stage": "approval_gate",
        "promo_type": promo_type,
        "bundle_config": bundle_config
    }

def main(args: Dict[str, Any]) -> Dict[str, Any]:
    return calc_margin(
        items=args["items"],
        proposed_discount_pct=args["proposed_discount_pct"],
        target_margin_pct=args.get("target_margin_pct", 20),
        promo_type=args.get("promo_type", "discount"),
        bundle_config=args.get("bundle_config")
    )

if __name__ == "__main__":
    import sys, json
    print(json.dumps(main(json.loads(sys.argv[1]))))
```