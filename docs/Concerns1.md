Critical Blockers:

OAuth tokens stored in plain text

Missing token refresh logic

No Organization model

No email verification

Legal docs missing (example Terms of Service & spam prevention)

No email verification for account security and spam prevention

No customer dashboard to view connections and billing

Missing Features:

Team/member management with roles

Usage-based metering

API key generation for customers

SSO/SAML for enterprise

GDPR data export and deletion

Advanced analytics

Broken Flows for User Sign-Up:

Google Ads OAuth (Matt should have done this)

17 tokens stored in plain text

Meta token refresh needed when the user signs in

Email verification never happens

Salesforce connection works but does not pull data

Salesforce missing data-fetching endpoints

Dashboards for signed-up users do not have connections linked to their Google Ads

Dashboards for signed-up users do not have connections linked to their Salesforce

AI analyst exists but it is unclear if it is wired to SaaS user data

Critical Bottlenecks:

FastAPI only has 1 worker process; limited to ~100–200 req/sec

Database pool code currently allows only 30 connections per DB

Celery workers can currently handle only ~30 users

DB connections: 30 per database, 2–3 queries per user

Rate limit: 100 req/min/user; cannot handle abuse prevention

Query timeout is 2 minutes; simple queries pass, complex analytics fail

Memory: 4 GB backend, ~200 connections, heavy WebSocket usage\
