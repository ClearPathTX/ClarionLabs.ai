"""
Combined locustfile that imports all scenario user classes.

Run with:
    locust -f tests/load/scenarios/full_suite.py

Or run individual scenarios:
    locust -f tests/load/scenarios/dashboard.py
    locust -f tests/load/scenarios/full_suite.py --tags dashboard

User distribution is controlled by the weight class attribute.
"""
from tests.load.scenarios.dashboard import DashboardUser
from tests.load.scenarios.ai_analyst import AIAnalystUser
from tests.load.scenarios.webhooks import MetaWebhookUser
from tests.load.scenarios.crm_enhancement import CRMLeadUser
from tests.load.scenarios.messenger import MessengerUser
from tests.load.scenarios.infra_metrics import InfraMetricsCollector  # noqa: F401 — fixed_count=1

# Weights model real traffic distribution
DashboardUser.weight = 10  # Most common user type
CRMLeadUser.weight = 8
MessengerUser.weight = 6
MetaWebhookUser.weight = 5  # Webhook traffic
AIAnalystUser.weight = 3  # Lower weight, expensive LLM calls