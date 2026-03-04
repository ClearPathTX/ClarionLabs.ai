"""
CRM lead operations load test scenario.

Simulates CRM lead management: listing, detail views, and creation.
Target: Handle 1000 queries with acceptable latency.
Mix: ~70% reads (list + detail), ~30% writes (create).

Endpoints tested:
    GET  /crm/leads          (paginated list)
    GET  /crm/leads/{id}     (detail)
    POST /crm/leads          (create)
"""
import random

from locust import HttpUser, task, between, tag
from loguru import logger

from tests.load.common.auth import AuthMixin
from tests.load.common.checks import check_response
from tests.load.common.payloads import random_lead_create


class CRMLeadUser(AuthMixin, HttpUser):
    """Simulates CRM lead management operations."""

    wait_time = between(1, 3)

    def on_start(self):
        self.authenticate()
        self._lead_ids = []

    @tag("crm", "list")
    @task(5)
    def list_leads(self):
        page = random.randint(1, 10)
        with self.client.get(
            f"/crm/leads?page={page}&page_size=50",
            headers=self.auth_headers,
            catch_response=True,
            name="/crm/leads [list]",
            timeout=10,
        ) as response:
            check_response(self, response)
            # Capture lead IDs for detail lookups
            if response.status_code == 200:
                try:
                    data = response.json()
                    leads = data.get("leads", data.get("items", []))
                    for lead in leads[:5]:
                        lead_id = lead.get("id") or lead.get("lead_id")
                        if lead_id and lead_id not in self._lead_ids:
                            self._lead_ids.append(lead_id)
                except Exception as e:
                    logger.warning(f"Failed to parse CRM leads response: {e}")

    @tag("crm", "detail")
    @task(3)
    def get_lead_detail(self):
        if not self._lead_ids:
            return
        lead_id = random.choice(self._lead_ids)
        with self.client.get(
            f"/crm/leads/{lead_id}",
            headers=self.auth_headers,
            catch_response=True,
            name="/crm/leads/{id} [detail]",
            timeout=10,
        ) as response:
            check_response(self, response)

    @tag("crm", "create")
    @task(2)
    def create_lead(self):
        with self.client.post(
            "/crm/leads",
            json=random_lead_create(),
            headers=self.auth_headers,
            catch_response=True,
            name="/crm/leads [create]",
            timeout=10,
        ) as response:
            check_response(self, response)