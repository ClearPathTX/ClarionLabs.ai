"""
Dashboard load test scenario.

Simulates users browsing the analytics dashboard.
Target: 100 concurrent users, p95 < 500ms, full dashboard load < 2s.

Endpoints tested:
    GET /analytics/kpis
    GET /analytics/campaigns
    GET /analytics/timeseries
    GET /analytics/facilities
    GET /health
"""
from locust import HttpUser, task, between, tag

from tests.load.common.auth import AuthMixin
from tests.load.common.checks import check_response


class DashboardUser(AuthMixin, HttpUser):
    """Simulates a user viewing the analytics dashboard."""

    wait_time = between(2, 5)

    def on_start(self):
        self.authenticate()

    @tag("dashboard", "kpi")
    @task(5)
    def get_kpis(self):
        with self.client.get(
            "/analytics/kpis",
            headers=self.auth_headers,
            catch_response=True,
            name="/analytics/kpis",
            timeout=10,
        ) as response:
            check_response(self, response)

    @tag("dashboard", "campaigns")
    @task(3)
    def get_campaigns(self):
        with self.client.get(
            "/analytics/campaigns",
            headers=self.auth_headers,
            catch_response=True,
            name="/analytics/campaigns",
            timeout=10,
        ) as response:
            check_response(self, response)

    @tag("dashboard", "timeseries")
    @task(3)
    def get_timeseries(self):
        with self.client.get(
            "/analytics/timeseries",
            headers=self.auth_headers,
            catch_response=True,
            name="/analytics/timeseries",
            timeout=10,
        ) as response:
            check_response(self, response)

    @tag("dashboard", "facilities")
    @task(2)
    def get_facilities(self):
        with self.client.get(
            "/analytics/facilities",
            headers=self.auth_headers,
            catch_response=True,
            name="/analytics/facilities",
            timeout=10,
        ) as response:
            check_response(self, response)

    @tag("dashboard", "health")
    @task(1)
    def health_check(self):
        """Baseline health check to measure infrastructure overhead."""
        with self.client.get(
            "/health",
            catch_response=True,
            name="/health",
            timeout=10,
        ) as response:
            check_response(self, response)