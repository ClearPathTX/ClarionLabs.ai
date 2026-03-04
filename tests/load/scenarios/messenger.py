"""
Messenger conversations load test scenario.

Simulates messenger activity: listing, reading, and sending messages.
Target: 200 concurrent conversations.

Endpoints tested:
    GET  /messenger/conversations
    GET  /messenger/conversations/{lead_id}/messages
    POST /messenger/conversations/{lead_id}/send
    GET  /fb-messenger/conversations
"""
import random

from locust import HttpUser, task, between, tag
from loguru import logger

from tests.load.common.auth import AuthMixin
from tests.load.common.checks import check_response
from tests.load.common.payloads import random_message_send


class MessengerUser(AuthMixin, HttpUser):
    """Simulates messenger conversation activity."""

    wait_time = between(2, 5)

    def on_start(self):
        self.authenticate()
        self._lead_ids = []
        try:
            self._fetch_conversation_leads()
        except Exception as e:
            # Setup failure must not prevent tasks from running.
            # list_conversations and list_fb_conversations work without lead IDs.
            logger.warning(f"Messenger setup failed (non-fatal): {e}")

    def _fetch_conversation_leads(self):
        """Pre-fetch lead IDs from existing conversations."""
        response = self.client.get(
            "/messenger/conversations?limit=20",
            headers=self.auth_headers,
            name="/messenger/conversations [setup]",
            timeout=15,
        )
        if response.status_code == 200:
            try:
                data = response.json()
                conversations = data.get("conversations", [])
                for conv in conversations:
                    lead = conv.get("lead", {})
                    lead_id = lead.get("id") or lead.get("lead_id")
                    if lead_id:
                        self._lead_ids.append(lead_id)
            except Exception as e:
                logger.warning(f"Failed to parse messenger conversations: {e}")

    @tag("messenger", "list")
    @task(4)
    def list_conversations(self):
        with self.client.get(
            "/messenger/conversations?limit=50",
            headers=self.auth_headers,
            catch_response=True,
            name="/messenger/conversations",
            timeout=10,
        ) as response:
            check_response(self, response)

    @tag("messenger", "messages")
    @task(3)
    def get_messages(self):
        if not self._lead_ids:
            return
        lead_id = random.choice(self._lead_ids)
        with self.client.get(
            f"/messenger/conversations/{lead_id}/messages",
            headers=self.auth_headers,
            catch_response=True,
            name="/messenger/conversations/{id}/messages",
            timeout=10,
        ) as response:
            check_response(self, response)

    @tag("messenger", "send")
    @task(2)
    def send_message(self):
        if not self._lead_ids:
            return
        lead_id = random.choice(self._lead_ids)
        with self.client.post(
            f"/messenger/conversations/{lead_id}/send",
            json=random_message_send(lead_id),
            headers=self.auth_headers,
            catch_response=True,
            name="/messenger/conversations/{id}/send",
            timeout=10,
        ) as response:
            check_response(self, response)

    @tag("messenger", "fb-messenger")
    @task(2)
    def list_fb_conversations(self):
        with self.client.get(
            "/fb-messenger/conversations?limit=50",
            headers=self.auth_headers,
            catch_response=True,
            name="/fb-messenger/conversations",
            timeout=10,
        ) as response:
            if response.status_code == 404:
                response.success()  # endpoint not deployed yet
                return
            check_response(self, response)