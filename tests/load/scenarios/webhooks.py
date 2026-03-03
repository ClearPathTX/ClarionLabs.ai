"""
Meta Lead Ads webhook load test scenario.

Simulates webhook events hitting the lead sync endpoint.
Target: 500 events/minute (~8.3 per second).

Uses JWT auth (the /meta-leads/sync endpoint requires tenant context).
Each user sends 1 req/sec via constant_throughput(1).
Run with 8-9 users to hit 500/min target.

Endpoints tested:
    POST /meta-leads/sync
"""
from locust import HttpUser, task, constant_throughput, tag

from tests.load.common.auth import AuthMixin
from tests.load.common.checks import check_response
from tests.load.common.payloads import meta_lead_sync_payload


class MetaWebhookUser(AuthMixin, HttpUser):
    """Simulates Meta Lead Ads webhook events."""

    # 1 req/sec per user; use 8-9 users for 500/min
    wait_time = constant_throughput(1)

    def on_start(self):
        self.authenticate()

    @tag("webhook", "meta-leads")
    @task
    def sync_leads(self):
        payload = meta_lead_sync_payload()
        with self.client.post(
            "/meta-leads/sync",
            json=payload,
            headers=self.auth_headers,
            catch_response=True,
            name="/meta-leads/sync [webhook]",
            timeout=5,
        ) as response:
            check_response(self, response)
            # Track processing time against 1-second threshold
            if response.status_code == 200 and response.elapsed.total_seconds() > 1.0:
                response.failure(
                    f"Webhook processing exceeded 1s: "
                    f"{response.elapsed.total_seconds():.2f}s"
                )