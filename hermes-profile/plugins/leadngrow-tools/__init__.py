"""Lead n Grow custom tools plugin"""

import sys
from pathlib import Path

# Add skill directories to path for imports
SKILLS_ROOT = Path(__file__).parent.parent.parent / "skills"
for skill_dir in ["calc-margin", "ingest-api", "parse-file", "generate-campaign", "approval-gate", "trigger-engine", "scraper", "pdca-metrics"]:
    sys.path.insert(0, str(SKILLS_ROOT / skill_dir))

# Import the skill implementations
from calc_margin import calc_margin
from ingest_api import ingest_api
from parse_file import parse_file
from generate_campaign import generate_campaign
from approval_gate import approval_gate
from trigger_engine import trigger_engine
from scraper import scraper
from pdca_metrics import pdca_metrics

import json

# Create the custom toolset
from toolsets import create_custom_toolset
create_custom_toolset('leadngrow-core', 'Lead n Grow core marketing automation tools', [
    'calc_margin', 'ingest_api', 'parse_file', 'generate_campaign', 
    'approval_gate', 'trigger_engine', 'scraper', 'pdca_metrics'
])

def register(ctx):
    """Register Lead n Grow tools with Hermes plugin context"""
    
    # Register calc_margin tool
    ctx.register_tool(
        name="calc_margin",
        toolset="leadngrow-core",
        schema={
            "name": "calc_margin",
            "description": "Calculate promo financial feasibility: max 30% discount, target 20% net margin",
            "parameters": {
                "type": "object",
                "properties": {
                    "items": {
                        "type": "array",
                        "description": "Slow-moving items with cost/stock data",
                        "items": {
                            "type": "object",
                            "properties": {
                                "sku": {"type": "string"},
                                "name": {"type": "string"},
                                "stock": {"type": "number"},
                                "unit_cost": {"type": "number"},
                                "current_price": {"type": "number"},
                                "days_idle": {"type": "number"}
                            },
                            "required": ["sku", "stock", "unit_cost", "current_price"]
                        }
                    },
                    "proposed_discount_pct": {"type": "number", "minimum": 0, "maximum": 30},
                    "target_margin_pct": {"type": "number", "default": 20},
                    "promo_type": {"type": "string", "enum": ["discount", "bundle", "buy_x_get_y", "cashback"], "default": "discount"},
                    "bundle_config": {"type": "object"}
                },
                "required": ["items", "proposed_discount_pct"]
            }
        },
        handler=lambda args: json.dumps(calc_margin(**args)),
        description="Calculate promo financial feasibility",
        emoji="💰"
    )
    
    # Register ingest_api tool
    ctx.register_tool(
        name="ingest_api",
        toolset="leadngrow-core",
        schema={
            "name": "ingest_api",
            "description": "Pull data from configured REST API endpoints (WMS, Sales, GoFood)",
            "parameters": {
                "type": "object",
                "properties": {
                    "endpoint_id": {"type": "string", "enum": ["wms-inventory", "sales-pos", "gofood"]},
                    "params": {"type": "object"},
                    "override_url": {"type": "string"}
                },
                "required": ["endpoint_id"]
            }
        },
        handler=lambda args: json.dumps(ingest_api(**args)),
        description="Fetch data from configured API endpoints",
        emoji="🔌"
    )
    
    # Register parse_file tool
    ctx.register_tool(
        name="parse_file",
        toolset="leadngrow-core",
        schema={
            "name": "parse_file",
            "description": "Parse uploaded file (Excel/CSV/PDF/Image) - structured JSON",
            "parameters": {
                "type": "object",
                "properties": {
                    "file_base64": {"type": "string"},
                    "mime_type": {"type": "string"},
                    "source": {"type": "string", "enum": ["sales", "inventory", "competitor", "financial", "general"]},
                    "filename": {"type": "string", "default": ""}
                },
                "required": ["file_base64", "mime_type", "source"]
            }
        },
        handler=lambda args: json.dumps(parse_file(**args)),
        description="Parse uploaded files to structured JSON",
        emoji="📄"
    )
    
    # Register generate_campaign tool
    ctx.register_tool(
        name="generate_campaign",
        toolset="leadngrow-core",
        schema={
            "name": "generate_campaign",
            "description": "Create campaign strategy (acquisition/bonding/reactivation) from trigger & data",
            "parameters": {
                "type": "object",
                "properties": {
                    "trigger_type": {"type": "string", "enum": ["time", "inventory", "data_inflow"]},
                    "trigger_detail": {"type": "object"},
                    "data_summary": {"type": "object"},
                    "business_goal": {"type": "string", "enum": ["acquisition", "bonding", "reactivation"]},
                    "schedule_type": {"type": "string", "enum": ["annual", "incidental"]},
                    "calendar_context": {"type": "object"}
                },
                "required": ["trigger_type", "trigger_detail", "data_summary", "business_goal", "schedule_type"]
            }
        },
        handler=lambda args: json.dumps(generate_campaign(**args)),
        description="Generate marketing campaign strategy",
        emoji="📋"
    )
    
    # Register approval_gate tool
    ctx.register_tool(
        name="approval_gate",
        toolset="leadngrow-core",
        schema={
            "name": "approval_gate",
            "description": "Human-in-the-loop approval gate: present/approve/revise/reject campaigns",
            "parameters": {
                "type": "object",
                "properties": {
                    "campaign_id": {"type": "string"},
                    "action": {"type": "string", "enum": ["present", "approve", "revise", "reject", "status"]},
                    "summary": {"type": "object"},
                    "notes": {"type": "string"},
                    "decided_by": {"type": "string"}
                },
                "required": ["campaign_id", "action"]
            }
        },
        handler=lambda args: json.dumps(approval_gate(**args)),
        description="Approval gate for campaign decisions",
        emoji="✅"
    )
    
    # Register trigger_engine tool
    ctx.register_tool(
        name="trigger_engine",
        toolset="leadngrow-core",
        schema={
            "name": "trigger_engine",
            "description": "Manage time/inventory/data-inflow triggers for campaign automation",
            "parameters": {
                "type": "object",
                "properties": {
                    "trigger_type": {"type": "string", "enum": ["time", "inventory", "data_inflow"]},
                    "config": {"type": "object"},
                    "action": {"type": "string", "enum": ["create", "list", "disable", "test"], "default": "create"}
                },
                "required": ["trigger_type", "config"]
            }
        },
        handler=lambda args: json.dumps(trigger_engine(**args)),
        description="Trigger engine for campaign automation",
        emoji="⏰"
    )
    
    # Register scraper tool
    ctx.register_tool(
        name="scraper",
        toolset="leadngrow-core",
        schema={
            "name": "scraper",
            "description": "Scrape competitor data, social media trends, GoFood promos",
            "parameters": {
                "type": "object",
                "properties": {
                    "source": {"type": "string", "enum": ["gofood", "instagram", "competitor"]},
                    "config": {"type": "object"},
                    "action": {"type": "string", "enum": ["run", "test"], "default": "run"}
                },
                "required": ["source"]
            }
        },
        handler=lambda args: json.dumps(scraper(**args)),
        description="Web scraping for market intelligence",
        emoji="🕷️"
    )
    
    # Register pdca_metrics tool
    ctx.register_tool(
        name="pdca_metrics",
        toolset="leadngrow-core",
        schema={
            "name": "pdca_metrics",
            "description": "Calculate PDCA metrics (views, engagement, conversions, revenue) vs plan",
            "parameters": {
                "type": "object",
                "properties": {
                    "campaign_id": {"type": "string"},
                    "actuals": {"type": "object"},
                    "plan": {"type": "object"},
                    "action": {"type": "string", "enum": ["calculate"], "default": "calculate"}
                },
                "required": ["campaign_id", "actuals"]
            }
        },
        handler=lambda args: json.dumps(pdca_metrics(**args)),
        description="PDCA metrics calculation",
        emoji="📊"
    )

print("Lead n Grow tools plugin loaded successfully")