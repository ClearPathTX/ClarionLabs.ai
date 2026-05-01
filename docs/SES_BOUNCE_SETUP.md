# SES Bounce / Complaint Pipeline — AWS Setup Runbook

This runbook walks through the AWS-side configuration required to activate the
`/webhooks/ses` bounce-handling endpoint that ships in this repo. Code changes
are already deployed when you start; this doc covers only the AWS console and
ECS env-var work.

**What this enables:** SES publishes every bounce and complaint to an SNS
topic, which POSTs to our webhook, which records the event and adds permanent
bounces + all complaints to a global suppression list. `EmailService.send_email`
short-circuits any future send to a suppressed address. The result: untracked
bounces stop accumulating against our sender reputation, and we have an audit
trail of non-delivery for compliance.

**Do staging first, prod second.** The steps are identical except for naming.
ARNs and names you collect along the way feed directly into ECS env vars in
step 5.

**Prereqs:**
- AWS SSO authenticated: `aws sso login --profile AdministratorAccess-101248947959`
- The webhook code is deployed (this branch is merged + the backend service has
  been redeployed; otherwise the SNS confirmation in step 3 will hang).
- The sending domain is already verified in SES (it is — current production sends
  go through `email-smtp.us-east-2.amazonaws.com`).

---

## 1. Create the SNS topic

This is the channel SES publishes bounce/complaint events to. The webhook
subscribes to it.

**Console:** SNS → Topics → **Create topic**

| Field | Value |
|---|---|
| Type | **Standard** (NOT FIFO — SES emits Standard) |
| Name | `clearpath-ses-bounces-staging` (later: `clearpath-ses-bounces-prod`) |
| Display name | leave blank |
| Encryption | leave default (AWS-managed key) |
| Access policy | keep default JSON; we replace it in step 2 |
| Retry policy / status logging | leave defaults |

After creation, copy the **Topic ARN**. It looks like
`arn:aws:sns:us-east-2:101248947959:clearpath-ses-bounces-staging`. Save it for
step 5.

**CLI equivalent:**
```bash
AWS_PROFILE=AdministratorAccess-101248947959 aws sns create-topic \
  --name clearpath-ses-bounces-staging \
  --region us-east-2
```

---

## 2. Allow SES to publish to the topic

By default, only the AWS account itself can publish to an SNS topic. SES is a
separate service principal; without this access policy, attaching the topic to
a Configuration Set in step 4 will fail.

**Console:** SNS → Topics → `clearpath-ses-bounces-staging` → **Edit** →
**Access policy**

Replace the policy with:

```json
{
  "Version": "2008-10-17",
  "Statement": [
    {
      "Sid": "AllowSESPublish",
      "Effect": "Allow",
      "Principal": {"Service": "ses.amazonaws.com"},
      "Action": "sns:Publish",
      "Resource": "arn:aws:sns:us-east-2:101248947959:clearpath-ses-bounces-staging",
      "Condition": {
        "StringEquals": {"aws:SourceAccount": "101248947959"}
      }
    }
  ]
}
```

The `aws:SourceAccount` condition is the critical confused-deputy guard — it
prevents another AWS account that knows the topic ARN from spoofing SES sends
into our pipeline.

For prod, swap the resource ARN's last segment to `clearpath-ses-bounces-prod`.

---

## 3. Subscribe the webhook to the topic

Tells SNS to POST every published message to our endpoint.

**Console:** SNS → Topics → topic → **Create subscription**

| Field | Value |
|---|---|
| Topic ARN | auto-filled |
| Protocol | **HTTPS** |
| Endpoint | `https://staging-api.clarionlabs.ai/webhooks/ses` (prod: `https://api.clarionlabs.ai/webhooks/ses`) |
| Enable raw message delivery | **OFF** — leave unchecked |
| Filter policy / redrive | leave defaults |

**Why raw delivery must be off:** the verifier expects the wrapped SNS envelope
(`Type`, `MessageId`, `Signature`, `SigningCertURL`). With raw delivery enabled,
SNS strips the envelope and the route only sees the inner SES JSON — signature
verification then fails 100% of the time.

**What happens immediately:** SNS POSTs a `SubscriptionConfirmation` message to
the endpoint. The route auto-confirms by GETing the embedded `SubscribeURL`.
Within ~5 seconds the subscription's status flips from "Pending confirmation"
to "Confirmed".

**If it stays Pending:**
- The endpoint must already have this code deployed before subscribing
  (do step 7 first if not).
- Check ECS logs for `SES webhook: confirmed SNS subscription` — that's the
  success line.
- A `403 Invalid SNS signature` in the logs usually means
  `AWS_SES_SIGNATURE_VERIFY_ENABLED=false` slipped into staging by accident, or
  the request was forged. Confirmation messages are signed too.
- Click **Request confirmation** in the SNS console to resend without
  recreating the subscription.

---

## 4. Create the SES Configuration Set

The Configuration Set is the SES feature that says "for any mail tagged with
this set, publish events here." It's the bridge between SES and the SNS topic.

**Console:** Amazon SES → **Configuration sets** → **Create set**

| Field | Value |
|---|---|
| Name | `clearpath-staging` (later: `clearpath-prod`) — short string; ends up in an SMTP header on every outbound message |
| Sending IP pool | leave default |
| Tracking options | leave defaults |
| Reputation options | **Reputation metrics enabled** ON |

Click **Create set**.

Then add the event destination on the new set's page:

**Event destinations** tab → **Add destination**

| Field | Value |
|---|---|
| Event types | check **Hard bounces** and **Complaints**. Leave the rest unchecked for v1 — Deliveries / Sends / Opens / Clicks generate enormous volume. |
| Destination type | **Amazon SNS** |
| SNS topic | select `clearpath-ses-bounces-staging` from the dropdown |
| Name | `bounces-and-complaints-to-sns` |

Click **Add destination**.

If the SNS topic doesn't appear in the dropdown, the access policy from step 2
didn't take — recheck it.

---

## 5. Set ECS env vars + Secrets Manager

Per CLAUDE.md, all five task definitions share the `clearpath/<env>/env`
Secrets Manager secret. Add three keys:

| Key | Value |
|---|---|
| `AWS_SES_BOUNCE_TOPIC_ARN` | the topic ARN from step 1 |
| `AWS_SES_CONFIGURATION_SET` | the configuration set name from step 4 (e.g. `clearpath-staging`) |
| `AWS_REGION` | `us-east-2` (probably already set; verify) |

**Console:** Secrets Manager → `clearpath/staging/env` → **Retrieve secret
value** → **Edit** → add the three keys → **Save**.

Then redeploy each ECS service so new tasks pick up the secret values:

```bash
AWS_PROFILE=AdministratorAccess-101248947959 ./scripts/deploy-ecs.sh \
  --env staging --skip-build
```

`--skip-build` is fine here because we're just rotating tasks to re-read the
secret — the code is unchanged at this point.

---

## 6. Run the migration

Two new tables (`email_delivery_events`, `email_suppressions`) must exist
before the webhook can insert into them.

```bash
AWS_PROFILE=AdministratorAccess-101248947959 aws ecs run-task \
  --cluster clearpath-prod \
  --task-definition clearpath-backend \
  --launch-type FARGATE \
  --network-configuration 'awsvpcConfiguration={subnets=[subnet-089b98fccbc590247,subnet-08d4c54a342129324],securityGroups=[sg-093af133e442f1a78],assignPublicIp=DISABLED}' \
  --overrides '{"containerOverrides":[{"name":"backend","command":["python","-m","alembic","upgrade","head"]},{"name":"nginx","command":["nginx","-g","daemon off;"]}]}' \
  --region us-east-2
```

For staging, swap `--cluster clearpath-prod` for the staging cluster name.

If it fails with an `alembic_version` mismatch (CPTS Backend can overwrite the
table with its own revision), follow the CLAUDE.md fix:

```sql
UPDATE alembic_version SET version_num = '150_crm_pre_screen_records';
```

Then re-run the upgrade.

---

## 7. Deploy the backend with the new code

```bash
AWS_PROFILE=AdministratorAccess-101248947959 ./scripts/deploy-ecs.sh \
  --env staging --service backend --wait
```

`--wait` holds until the new tasks are healthy. Confirm `/webhooks/ses` is
reachable:

```bash
curl -i https://staging-api.clarionlabs.ai/webhooks/ses
```

Expect **405 Method Not Allowed** (route exists; only POST is allowed). A
**404** means routing is broken — check that `ses_webhook_api` is in the
`app/main.py` imports and `app.include_router(ses_webhook_api.router)` is
present.

---

## 8. Smoke test with SES simulator addresses

SES has special "mailbox simulator" addresses that always trigger a specific
outcome. Sending to them does **not** affect sender reputation and does not
require the recipient to be a verified address.

| Address | Effect |
|---|---|
| `bounce@simulator.amazonses.com` | fires a hard bounce |
| `complaint@simulator.amazonses.com` | fires a complaint |
| `success@simulator.amazonses.com` | delivers normally (useful baseline) |

**To trigger a real send through the live app**, register a new SaaS account in
staging using `bounce@simulator.amazonses.com` as the email — that fires
`send_verification_email` to it.

Within ~30 seconds, verify in the staging DB:

```sql
SELECT event_type, bounce_type, recipient_email, created_at
FROM email_delivery_events
ORDER BY created_at DESC LIMIT 5;

SELECT email, reason, created_at
FROM email_suppressions
ORDER BY created_at DESC LIMIT 5;
```

You should see one row in each table. Then trigger another send to the same
simulator address (e.g. hit the resend-verification banner) and check the
backend logs — the line:

```
WARNING  Skipping send to bounce@simulator.amazonses.com: address is on the suppression list
```

means the gate is working.

Repeat with `complaint@simulator.amazonses.com`.

---

## 9. Promote to production

Repeat steps 1–7 with `-prod` suffixes. Step 8 is staging-only — don't smoke
prod with simulator addresses unless you want suppression rows for them in the
prod DB (cosmetic but unnecessary).

After production is live, monitor the first few days:

- Check `email_delivery_events` row count daily. A sudden spike of bounces
  usually means a list-import problem, not a real reputation issue.
- Check `email_suppressions` count. Industry-healthy hard-bounce rate is
  <0.5% of sends. Higher than ~2% and SES will start throttling.

---

## Troubleshooting

| Symptom | Likely cause |
|---|---|
| Subscription stays "Pending confirmation" | Webhook not deployed yet, or signature verify is rejecting the confirmation. Check ECS logs for the route. |
| `403 Invalid SNS signature` on real notifications | `cryptography` package not in the deployed image. Confirm `requirements.txt` was rebuilt and the image was re-pushed. |
| Bounces don't appear in DB after a known-bad send | Outbound mail isn't being tagged with the configuration set. Verify `AWS_SES_CONFIGURATION_SET` is present in the running task definition (check via `aws ecs describe-tasks`). |
| `403 non-AWS SNS host` in webhook logs | Subscription protocol is wrong, or raw message delivery is enabled. Recreate the subscription with HTTPS and raw delivery OFF. |
| `409 Conflict` / unique constraint error in webhook logs | Two notifications for the same address arrived in parallel. Harmless — `add_suppression` handles the race and returns the existing row. |
| Suppressed address keeps getting emailed | The `is_suppressed` lookup failed (DB hiccup). Check logs for `is_suppressed lookup failed`; the helper returns False on failure to avoid blocking sends — by design, but worth investigating. |

---

## How to manually unblock an address (no UI yet)

There's no admin UI for managing suppressions in v1. To remove an address (e.g.
support request after a typo), connect to the DB and:

```sql
DELETE FROM email_suppressions WHERE email = 'lower-cased-address@example.com';
```

Suppressions are by lowercased email, so make sure your delete target matches.
The historical event row in `email_delivery_events` should be left in place
for audit purposes.

If support requests for unblocks become regular, that's the signal to build a
small admin UI — defer until then.

---

## Files referenced

- `app/services/sns_signature.py` — SNS signature verifier
- `app/services/email_suppression.py` — `is_suppressed` / `add_suppression` helpers
- `app/services/email_service.py` — suppression check + `X-SES-CONFIGURATION-SET` header
- `app/routes/ses_webhook_api.py` — `POST /webhooks/ses` route
- `app/middleware/csrf_protection.py` — `/webhooks/ses` CSRF exemption
- `app/core/config.py` — `AWS_SES_*` settings block
- `alembic/versions/151_email_bounce_handling.py` — schema migration
- `tests/test_sns_signature.py`, `tests/test_email_suppression.py`,
  `tests/test_ses_webhook.py` — coverage
