---
name: trigger-engine
description: "Time, inventory, and data-inflow based triggers for campaign initiation"
version: 1.0.0
author: Lead n Grow Team
tags: [triggers, cron, webhook, scheduler, automation]
---

# Trigger Engine Skill

Monitors three trigger modes per PRD: Time-Based, Inventory-Based, Data-Inflow Based.

## Trigger Types

1. **Time-Based**: Cron-like schedule (tanggal 1 Agustus, 5 hari sebelum gajian 25-26, hari libur nasional)
2. **Inventory-Based**: Threshold check on WMS data (slow-moving > X hari atau > Y% dari total stok)
3. **Data-Inflow Based**: Fires immediately after user uploads a new file in frontend

## Implementation notes

- Time triggers: register with Hermes cron scheduler (timezone Asia/Jakarta)
- Inventory triggers: poll configured endpoint on polling_interval, evaluate threshold rule
- Data-inflow triggers: called by frontend upload handler after parse_file completes

## Tool contract

```yaml
name: check_trigger
description: Evaluate trigger conditions and return whether a campaign should start
parameters:
  type: object
  properties:
    trigger_type: { type: string, enum: [time, inventory, data_inflow] }
    config:
      type: object
      properties:
        date_expr: { type: string, description: "e.g. '2026-08-01' or 'payday-5'" }
        endpoint_id: { type: string }
        threshold_days_idle: { type: number, default: 60 }
        threshold_pct_stock: { type: number, default: 10 }
    context: { type: object }
  required: [trigger_type]
```

Returns `{ "should_trigger": bool, "reason": string, "suggested_goal": "acquisition|bonding|reactivation" }`