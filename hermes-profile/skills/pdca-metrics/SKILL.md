---
name: pdca-metrics
description: "Calculate PDCA metrics (views, engagement, conversion, ROI) for Stage 9 monitoring"
version: 1.0.0
author: Lead n Grow Team
tags: [pdca, metrics, monitoring, roi, analytics]
---

# PDCA Metrics Skill

Stage 9: monitors campaign performance and feeds results back to Stage 1 (Plan-Do-Check-Act loop).

## Metrics collected

- **Views/impressions** per channel (FB, IG, TikTok, GoFood)
- **Engagement**: interactions, comments, shares
- **Conversions**: orders attributed to campaign (via promo code / UTM)
- **Revenue & ROI**: actual revenue vs projected; actual vs target margin

## Output feeds back to Stage 1

`pdca_results` are stored in agent memory with the campaign_id so next planning cycle (Stage 1/3) can reference: which channels converted best, which items sold, which discount levels worked.

## Tool contract

```yaml
name: pdca_report
description: Generate PDCA performance report for a campaign
parameters:
  type: object
  properties:
    campaign_id: { type: string }
    period: { type: string, enum: [7d, 30d, 90d, all] }
    channels: { type: array, items: { type: string } }
  required: [campaign_id]
```

Returns standardized `PDCAMetrics` (see frontend/src/types/index.ts) including plan_vs_actual comparison.

## Note

Phase 3: pull real metrics from Meta Graph API / TikTok Analytics / GoFood merchant API.
Phase 1: mock metrics generator (implemented in frontend dummyData).