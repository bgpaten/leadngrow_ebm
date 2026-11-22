---
name: scraper
description: "Scrape competitor promos, social trends, GoFood data (Stage 2: Cek Ombak Eksternal)"
version: 1.0.0
author: Lead n Grow Team
tags: [scraping, competitor, gofood, social, trends]
---

# Scraper Skill

Stage 2 external scanning: competitor promo pages, social media conversations, GoFood menu/pricing.

## Targets per PRD

| Target | Method | Output |
|--------|--------|--------|
| GoFood competitor menus/prices | GoFood API / scraping | menu items, prices, ratings, promos |
| Competitor promos | Instagram/web scraping | promo type, discount %, period |
| Social conversations | hashtag/keyword search | sentiment, trending topics |
| Trending foods | platform trends | top keywords, seasonal patterns |

## Notes

- Respect robots.txt and rate limits; use official APIs where available (Meta Graph API, TikTok Business API)
- Output standardized `CompetitorPromo` schema (see frontend/src/types)
- Phase 3 implementation; Phase 1-2 use dummy data

## Tool contract

```yaml
name: scan_external
description: Scan external market trends and competitor activity
parameters:
  type: object
  properties:
    scan_type: { type: string, enum: [gofood, competitor_promos, social_trends, all] }
    location: { type: string, description: "e.g. Jakarta Selatan" }
    competitors: { type: array, items: { type: string } }
  required: [scan_type]
```