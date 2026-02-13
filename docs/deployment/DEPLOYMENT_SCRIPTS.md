# ClearPath ML Analytics - Deployment Scripts Guide

> **NOTE:** Production now runs on **AWS ECS Fargate** (cluster: `clearpath-prod`).
> Cluster ARN: `arn:aws:ecs:us-east-2:101248947959:cluster/clearpath-prod`
> The EC2-based deployment scripts below are **legacy** and no longer used for production.
> For ECS deployment, use `aws ecs update-service --cluster clearpath-prod --service <service-name> --force-new-deployment`.

Complete guide to the deployment scripts for ClearPath ML Analytics (legacy EC2 scripts).

---

## Overview

There are 3 main deployment scripts for managing your production deployment:

| Script | Purpose | When to Use |
|--------|---------|-------------|
| [deploy-to-aws-complete.sh](#deploy-to-aws-completesh) | Full application deployment | First-time setup or major updates |
| [verify_deployment.sh](#verify_deploymentsh) | Post-deployment health checks | After any deployment |
| [deploy-nginx.sh](#deploy-nginxsh) | Update Nginx configuration only | When changing routing or SSL configs |

---

## deploy-to-aws-complete.sh

**Complete sync and deployment of all application files to AWS**

### Usage

```bash
./scripts/deployment/deploy-to-aws-complete.sh <aws-host> [aws-user] [ssh-key] [remote-dir]
```

### Parameters

| Parameter | Default | Example | Description |
|-----------|---------|---------|-------------|
| `aws-host` | **Required** | `your-server-ip` or `clarionlabs.ai` | AWS server IP or domain |
| `aws-user` | `ubuntu` | `ec2-user` | SSH user on EC2 instance |
| `ssh-key` | `~/Documents/clearpath-prod-key.pem` | `~/.ssh/custom-key.pem` | Path to SSH private key |
| `remote-dir` | `/opt/clearpath-ml-analytics` | `/home/ubuntu/app` | Application directory on server |

### Examples

**Simple (using defaults):**
```bash
./scripts/deployment/deploy-to-aws-complete.sh your-server-ip
```

**With custom SSH key:**
```bash
./scripts/deployment/deploy-to-aws-complete.sh your-server-ip ubuntu ~/.ssh/my-key.pem
```

**Full custom configuration:**
```bash
./scripts/deployment/deploy-to-aws-complete.sh your-server-ip ubuntu ~/.ssh/key.pem /opt/myapp
```

**With domain name:**
```bash
./scripts/deployment/deploy-to-aws-complete.sh clarionlabs.ai
```

### What It Does

1. **Backend Sync** - Syncs all Python files, configs, and migrations
2. **Frontend Build** - Builds production React bundle locally
3. **Frontend Sync** - Syncs built frontend to server
4. **Environment** - Copies `.env` file if it exists (securely via SCP)
5. **Docker Deploy** - Rebuilds and restarts all Docker containers

### Step-by-Step Output

```
🚀 Complete Deployment to AWS Production Server
Server: your-server-ip
User: ubuntu
Remote Dir: /opt/clearpath-ml-analytics
SSH Key: /Users/bencastro/.ssh/clearpath-prod-key.pem

📦 Step 1/5: Syncing ALL backend files to AWS...
[rsync output]

🏗️  Step 2/5: Building production frontend...
[npm build output]

📦 Step 3/5: Syncing frontend to AWS...
[rsync output]

🔐 Step 4/5: Checking for environment files...
✅ .env file synced

🐳 Step 5/5: Rebuilding Docker containers on AWS...
[Docker build and startup output]

🎉 Deployment Complete!
```

### Success Indicators

- ✅ No errors during sync
- ✅ Frontend builds successfully
- ✅ Containers start without errors
- ✅ All 5 steps complete

### Troubleshooting

**SSH key permission error:**
```bash
chmod 400 ~/Documents/clearpath-prod-key.pem
```

**Cannot connect to server:**
```bash
ssh -i ~/Documents/clearpath-prod-key.pem ubuntu@your-server-ip
```

**Docker build fails:**
```bash
# SSH to server and check Docker
ssh -i ~/Documents/clearpath-prod-key.pem ubuntu@your-server-ip
cd /opt/clearpath-ml-analytics
docker-compose logs backend
```

---

## verify_deployment.sh

**Post-deployment health checks and verification**

### Usage

```bash
./scripts/deployment/verify_deployment.sh
```

### What It Checks

1. **API Endpoints** (HTTP status)
   - `/health` - Basic health check
   - `/manual-actions/` - Manual actions API
   - `/recommendations/feedback` - Recommendations API
   - `/call-analysis/chat` - Call analysis API

2. **Database Tables**
   - `user` - User accounts table
   - `conversation` - Chat conversations table

3. **Background Services**
   - Celery workers status
   - Task queue availability

4. **Frontend Build**
   - Production build exists
   - JavaScript files present

5. **Core Features**
   - LLM services available
   - ML models loaded

6. **Database Data**
   - User count
   - Active users
   - Conversation count

### Example Output

```
ClearPath Deployment Verification
======================================

1. Checking API Endpoints
=========================
Checking Health endpoint... ✓ Accessible (HTTP 200)
Checking Manual Actions API... ✓ Accessible (HTTP 401)
Checking Recommendations API... ✓ Accessible (HTTP 401)
Checking Call Analysis API... ✓ Accessible (HTTP 200)

2. Checking Database Tables
===========================
Checking table 'user'... ✓ Exists (5 records)
Checking table 'conversation'... ✓ Exists (12 records)

3. Checking Background Services
===============================
Checking Celery workers... ✓ Running in Docker

4. Checking Frontend
====================
Checking frontend build... ✓ Built (8 JS files)

5. Feature Verification
=======================
Checking for LLM services... ✓ Present
Checking for ML models... ✓ Present

6. Quick Data Check
===================
Users:
  Total: 5
  Active: 3
Conversations:
  Total: 12
✅ Database accessible

======================================
Verification Complete
```

### Interpreting Results

| Status | Meaning | Action |
|--------|---------|--------|
| ✓ | Service/endpoint working | None, all good |
| ✗ | Service/endpoint failing | Check logs with `docker-compose logs` |
| ⚠️ | Warning detected | Review logs, may still work |
| ❌ | Critical error | Stop, investigate, check services |

---

## deploy-nginx.sh

**Update Nginx configuration without full deployment**

### Usage

```bash
./scripts/deployment/deploy-nginx.sh <aws-host> [aws-user] [ssh-key] [remote-dir]
```

### Parameters

Same as `deploy-to-aws-complete.sh`:

| Parameter | Default | Example |
|-----------|---------|---------|
| `aws-host` | **Required** | `your-server-ip` |
| `aws-user` | `ubuntu` | `ec2-user` |
| `ssh-key` | `~/Documents/clearpath-prod-key.pem` | Custom path |
| `remote-dir` | `/opt/clearpath-ml-analytics` | Custom path |

### Examples

```bash
# Simple usage
./scripts/deployment/deploy-nginx.sh your-server-ip

# With custom SSH key
./scripts/deployment/deploy-nginx.sh your-server-ip ubuntu ~/.ssh/my-key.pem
```

### What It Does

1. Copies `nginx/nginx.conf` to server
2. Restarts Nginx container
3. Displays Nginx logs
4. Tests API health

### When to Use

- ✅ Updating SSL certificates
- ✅ Adding new route patterns
- ✅ Changing security headers
- ✅ Updating proxy settings
- ❌ **NOT** for code changes (use full deployment)
- ❌ **NOT** for database migrations

### Example Output

```
🚀 Deploying nginx configuration to production...
Server: your-server-ip
Nginx config: /Users/bencastro/Documents/ClearPath/clearpath-ml-analytics/nginx/nginx.conf

📁 Copying nginx config...
🔄 Restarting nginx container...
⏳ Waiting for nginx to start...
📋 Nginx logs:
2025-12-08 10:15:42 [notice] 15#15: signal process started
2025-12-08 10:15:42 [notice] 15#15: reconfigured

✅ Nginx configuration deployed successfully!

🧪 Testing endpoints:
HTTP/1.1 200 OK
```

---

## Typical Deployment Workflow

### Full Deployment (new features, major updates)

```bash
# 1. Full application deployment
./scripts/deployment/deploy-to-aws-complete.sh your-server-ip

# 2. Verify everything works
./scripts/deployment/verify_deployment.sh

# 3. Monitor logs
ssh -i ~/Documents/clearpath-prod-key.pem ubuntu@your-server-ip
cd /opt/clearpath-ml-analytics
docker-compose logs -f
```

### Configuration-Only Update (Nginx, SSL)

```bash
# Just update Nginx config
./scripts/deployment/deploy-nginx.sh your-server-ip

# Verify Nginx restarted successfully
./scripts/deployment/verify_deployment.sh
```

### Quick Health Check

```bash
# Run verification from anywhere
./scripts/deployment/verify_deployment.sh
```

---

## Common Issues

### Issue: "SSH key not found"

**Error:**
```
❌ Error: SSH key not found at ~/Documents/clearpath-prod-key.pem
```

**Solution:**
```bash
# Check key exists
ls ~/Documents/clearpath-prod-key.pem

# Create/generate key if missing
ssh-keygen -t ed25519 -f ~/Documents/clearpath-prod-key.pem

# Set correct permissions
chmod 400 ~/Documents/clearpath-prod-key.pem
```

### Issue: "Cannot connect to server"

**Error:**
```
Permission denied (publickey)
```

**Solution:**
```bash
# Test SSH connection directly
ssh -i ~/Documents/clearpath-prod-key.pem ubuntu@your-server-ip

# If fails, check:
# 1. EC2 security group allows SSH (port 22)
# 2. Public key is in ~/.ssh/authorized_keys on server
# 3. SSH key has correct permissions (400)
```

### Issue: "Docker build fails"

**Error:**
```
failed to solve with frontend dockerfile.v0
```

**Solution:**
```bash
# SSH to server and check Docker
ssh -i ~/Documents/clearpath-prod-key.pem ubuntu@your-server-ip

# Check disk space
df -h

# Check Docker daemon
docker ps

# If stuck, restart Docker
sudo systemctl restart docker

# Try deploy again
./scripts/deployment/deploy-to-aws-complete.sh your-server-ip
```

### Issue: "Frontend build fails locally"

**Error:**
```
npm ERR! ERESOLVE could not resolve dependency peer
```

**Solution:**
```bash
# Clean and rebuild
cd Front_End_UI/clearpath-ui
rm -rf node_modules package-lock.json
npm install
npm run build
```

---

## Environment Variables

The scripts use these environment variables:

| Variable | Purpose | Required |
|----------|---------|----------|
| `AWS_HOST` | Server IP or domain | ✅ (argument) |
| `AWS_USER` | SSH username | Default: `ubuntu` |
| `SSH_KEY` | Path to SSH private key | Default: `~/Documents/clearpath-prod-key.pem` |
| `REMOTE_DIR` | App directory on server | Default: `/opt/clearpath-ml-analytics` |
| `LOCAL_DIR` | Auto-detected from script location | Auto |

---

## Security Considerations

1. **SSH Keys**
   - Never commit SSH keys to git
   - Keep keys in `~/.ssh` with 400 permissions
   - Rotate keys regularly

2. **Environment File**
   - `.env` is copied during deployment
   - Make sure it's in `.gitignore`
   - Contains sensitive data (API keys, passwords)

3. **Access Control**
   - Limit SSH access to your IP only
   - Use strong SSH key passphrases
   - Disable password authentication

4. **Deployment Authorization**
   - Only authorized developers should have SSH keys
   - Keep deployment logs for audit trail
   - Monitor server access

---

## Quick Reference Commands

```bash
# View deployment script options
./scripts/deployment/deploy-to-aws-complete.sh

# Full deployment
./scripts/deployment/deploy-to-aws-complete.sh your-server-ip

# Check deployment health
./scripts/deployment/verify_deployment.sh

# Update Nginx only
./scripts/deployment/deploy-nginx.sh your-server-ip

# SSH to server
ssh -i ~/Documents/clearpath-prod-key.pem ubuntu@your-server-ip

# View logs on server
docker-compose logs -f

# Restart services on server
docker-compose restart

# Check service status
docker-compose ps
```

---

**Last Updated:** February 12, 2026
**Status:** Legacy (production moved to ECS Fargate cluster `clearpath-prod`)
**Version:** 1.1

