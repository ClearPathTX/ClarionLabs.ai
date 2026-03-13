"""
AI Analyst load test scenario.

Simulates users querying LLM-powered insights.
Target: 50 concurrent users, p95 < 10 seconds.

Rate limit: 20 req/min per user (from rate_limit_service.py).
Wait time is set conservatively to stay under this limit.
429 responses are marked as success — rate limiting is correct behavior.

Endpoints tested:
    POST /llm/insights
    POST /meta-analyst/insights
    GET  /llm/health
"""
from locust import HttpUser, task, between, tag

from tests.load.common.auth import AuthMixin
from tests.load.common.checks import check_response
from tests.load.common.payloads import random_llm_query, random_meta_analyst_query


class AIAnalystUser(AuthMixin, HttpUser):
    """Simulates users querying the AI analyst."""

    wait_time = between(5, 15)  # Stay well under 20 req/min rate limit

    def on_start(self):
        self.authenticate()

    @tag("ai", "llm")
    @task(3)
    def query_llm_insights(self):
        with self.client.post(
            "/llm/insights",
            json=random_llm_query(),
            headers=self.auth_headers,
            catch_response=True,
            name="/llm/insights",
            timeout=30,
        ) as response:
            check_response(self, response)
            if response.status_code == 429:
                response.success()

    @tag("ai", "meta-analyst")
    @task(3)
    def query_meta_analyst(self):
        with self.client.post(
            "/meta-analyst/insights",
            json=random_meta_analyst_query(),
            headers=self.auth_headers,
            catch_response=True,
            name="/meta-analyst/insights",
            timeout=30,
        ) as response:
            check_response(self, response)
            if response.status_code == 429:
                response.success()

    @tag("ai", "health")
    @task(1)
    def check_llm_health(self):
        with self.client.get(
            "/llm/health",
            headers=self.auth_headers,
            catch_response=True,
            name="/llm/health",
        ) as response:
            check_response(self, response)