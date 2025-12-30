# ClearPath ML Analytics - AWS Deployment Guide

Complete guide for deploying ClearPath ML Analytics to AWS using Docker and EC2.

---

## 📋 Table of Contents

1. [AWS Infrastructure Overview](#aws-infrastructure-overview)
2. [Prerequisites](#prerequisites)
3. [AWS Setup](#aws-setup)
4. [Server Setup](#server-setup)
5. [Application Deployment](#application-deployment)
6. [CI/CD with GitHub Actions](#cicd-with-github-actions)
7. [Monitoring & Maintenance](#monitoring--maintenance)
8. [Cost Optimization](#cost-optimization)
9. [Troubleshooting](#troubleshooting)

---

## AWS Infrastructure Overview

### Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                        AWS Cloud (us-east-2)                     │
├─────────────────────────────────────────────────────────────────┤
│                                                                  │
│  ┌──────────────────┐         ┌──────────────────┐             │
│  │  Route 53        │────────▶│   ALB/CloudFront │             │
│  │  DNS             │         │   Load Balancer  │             │
│  └──────────────────┘         └─────────┬────────┘             │
│                                          │                       │
│                    ┌────────────────────┴────────────────┐     │
│                    │                                      │     │
│         ┌──────────▼──────────┐              ┌──────────▼──────┐
│         │   EC2 Instance       │              │   RDS PostgreSQL│
│         │   t3.medium/large    │─────────────▶│   (Existing)    │
│         │   Docker Compose     │              │                 │
│         │   - Backend (FastAPI)│              │  - clarion_     │
│         │   - Frontend (React) │              │    postgres     │
│         │   - Celery Workers   │              │  - clearpath_   │
│         │   - Redis            │              │    app_db       │
│         │   - Nginx            │              │                 │
│         └─────────────────────┘              └─────────────────┘
│                    │                                      │     │
│         ┌──────────▼──────────┐              ┌──────────▼──────┐
│         │  Security Group      │              │  Security Group  │
│         │  - 22 (SSH)          │              │  - 5432 (PG)     │
│         │  - 80 (HTTP)         │              │                  │
│         │  - 443 (HTTPS)       │              │                  │
│         └─────────────────────┘              └─────────────────┘
│                                                                  │
│  ┌──────────────────┐         ┌──────────────────┐             │
│  │  CloudWatch      │         │  S3 Bucket       │             │
│  │  Logs & Metrics  │         │  Backups         │             │
│  └──────────────────┘         └──────────────────┘             │
│                                                                  │
└─────────────────────────────────────────────────────────────────┘
```

### Current AWS Resources

✅ **Already Configured:**
- **RDS PostgreSQL**: `clarion-postgres.cnqa0yi2ao9u.us-east-2.rds.amazonaws.com`
  - Database 1: `clarion_postgres` (Google Ads marketing data)
  - Database 2: `clearpath_app_db` (Application data)
- **Region**: `us-east-2` (Ohio)

🔨 **To Be Created:**
- EC2 instance for application
- Security Groups
- Application Load Balancer (optional)
- Route 53 DNS configuration
- CloudWatch monitoring

---

## Prerequisites

### Required Information

- [x] AWS Account with admin access
- [x] AWS RDS PostgreSQL credentials (already have)
- [x] Anthropic API key (already have)
- [x] Domain name: `clarion.clearpathtx.com`
- [ ] AWS Access Key ID and Secret
- [ ] SSH key pair for EC2 access

### Local Tools

```bash
# Install AWS CLI
# macOS
brew install awscli

# Verify installation
aws --version

# Configure AWS credentials
aws configure
```

---

## AWS Setup

### Step 1: Create EC2 Instance

#### 1.1 Launch Instance

1. **Log into AWS Console**: https://console.aws.amazon.com
2. Navigate to **EC2** → **Instances** → **Launch Instance**
3. **Configure instance:**

```yaml
Name: clearpath-ml-analytics-prod
AMI: Ubuntu Server 22.04 LTS (HVM), SSD Volume Type
Architecture: 64-bit (x86)
Instance Type: t3.medium (2 vCPU, 4 GB RAM) or t3.large (2 vCPU, 8 GB RAM)
Key Pair: Create new "clearpath-prod-key" or use existing
```

#### 1.2 Configure Storage

```yaml
Root Volume: 30 GB gp3 SSD
```

#### 1.3 Configure Network

```yaml
VPC: Default VPC (or create new)
Subnet: Public subnet with auto-assign public IP
Auto-assign public IP: Enable
```

#### 1.4 Create Security Group

**Name**: `clearpath-sg-prod`

| Type  | Protocol | Port Range | Source         | Description           |
|-------|----------|------------|----------------|-----------------------|
| SSH   | TCP      | 22         | Your IP/0.0.0.0/0 | SSH access         |
| HTTP  | TCP      | 80         | 0.0.0.0/0      | HTTP traffic          |
| HTTPS | TCP      | 443        | 0.0.0.0/0      | HTTPS traffic         |
| Custom| TCP      | 8000       | 0.0.0.0/0      | Backend API (temp)    |

#### 1.5 Launch Instance

1. Review configuration
2. Click **Launch Instance**
3. **Download key pair** file (e.g., `clearpath-prod-key.pem`)
4. Save key pair securely

```bash
# Set correct permissions on key file
chmod 400 ~/Downloads/clearpath-prod-key.pem
mv ~/Downloads/clearpath-prod-key.pem ~/.ssh/
```

### Step 2: Configure RDS Security Group

Allow EC2 instance to access RDS:

1. Go to **RDS** → **Databases** → `clarion-postgres`
2. Click on **VPC security groups**
3. **Edit inbound rules** → **Add rule**:

| Type       | Protocol | Port | Source                  | Description      |
|------------|----------|------|-------------------------|------------------|
| PostgreSQL | TCP      | 5432 | `clearpath-sg-prod` (SG)| EC2 to RDS       |

### Step 3: Allocate Elastic IP (Recommended)

1. Go to **EC2** → **Elastic IPs** → **Allocate Elastic IP address**
2. **Associate** the Elastic IP with your EC2 instance
3. **Note the IP address** (e.g., `3.145.123.45`)

### Step 4: Configure Route 53 DNS

1. Go to **Route 53** → **Hosted zones**
2. Select your domain: `clearpathtx.com`
3. **Create Record**:

```yaml
Record name: clarion
Record type: A
Value: <Your Elastic IP>
TTL: 300
Routing policy: Simple
```

### Step 5: Request SSL Certificate (ACM)

1. Go to **AWS Certificate Manager** → **Request certificate**
2. **Domain names**:
   - `clarion.clearpathtx.com`
   - `*.clarion.clearpathtx.com` (optional wildcard)
3. **Validation method**: DNS validation
4. **Add CNAME records** to Route 53 (ACM provides them)
5. Wait for certificate to be **Issued** (5-30 minutes)

---

## Server Setup

### Step 1: Connect to EC2 Instance

```bash
# Get instance public IP from AWS Console
EC2_IP="<your-elastic-ip>"

# SSH into instance
ssh -i ~/.ssh/clearpath-prod-key.pem ubuntu@$EC2_IP
```

### Step 2: Update System

```bash
# Update packages
sudo apt update && sudo apt upgrade -y

# Install essential tools
sudo apt install -y git curl wget htop unzip
```

### Step 3: Install Docker

```bash
# Install Docker
curl -fsSL https://get.docker.com -o get-docker.sh
sudo sh get-docker.sh

# Add user to docker group
sudo usermod -aG docker ubuntu

# Install Docker Compose
sudo curl -L "https://github.com/docker/compose/releases/download/v2.24.0/docker-compose-$(uname -s)-$(uname -m)" -o /usr/local/bin/docker-compose
sudo chmod +x /usr/local/bin/docker-compose

# Verify installation
docker --version
docker-compose --version

# IMPORTANT: Log out and back in for docker group to take effect
exit
ssh -i ~/.ssh/clearpath-prod-key.pem ubuntu@$EC2_IP
```

### Step 4: Set Up Application Directory

```bash
# Create application directory
sudo mkdir -p /opt/clearpath-ml-analytics
sudo chown -R ubuntu:ubuntu /opt/clearpath-ml-analytics
cd /opt/clearpath-ml-analytics
```

---

## Application Deployment

### Step 1: Clone Repository

```bash
# Generate SSH key for GitHub (if deploying from private repo)
ssh-keygen -t ed25519 -C "clearpath-prod@server" -f ~/.ssh/github_deploy
cat ~/.ssh/github_deploy.pub
# Add this public key to GitHub repo: Settings → Deploy keys

# Clone repository
cd /opt/clearpath-ml-analytics
git clone <your-repo-url> .

# OR if using HTTPS:
git clone https://github.com/yourusername/clearpath-ml-analytics.git .
```

### Step 2: Create Production Environment File

```bash
# Create .env file
nano .env
```

**Paste the following (update values):**

```bash
# =============================================================================
# CLEARPATH ML ANALYTICS - AWS PRODUCTION ENVIRONMENT
# =============================================================================

# ------------------------------------------------------------------------------
# AWS RDS POSTGRES DATABASES
# ------------------------------------------------------------------------------
POSTGRES_SERVER=clarion-postgres.cnqa0yi2ao9u.us-east-2.rds.amazonaws.com
POSTGRES_USER=postgres
POSTGRES_PASSWORD=$Shrugged552!
POSTGRES_DB=clarion_postgres
POSTGRES_PORT=5432

APP_DB_SERVER=clarion-postgres.cnqa0yi2ao9u.us-east-2.rds.amazonaws.com
APP_DB_USER=postgres
APP_DB_PASSWORD=$Shrugged552!
APP_DB_NAME=clearpath_app_db
APP_DB_PORT=5432

# ------------------------------------------------------------------------------
# SECURITY SETTINGS
# ------------------------------------------------------------------------------
SECRET_KEY=c0ea8bac57088cd5bfb7a364abbe054021df70eaa2444f9bffb01b09c5408abd
API_KEY=af67570a239bdb5fd0cb2e9730991ea4
ACCESS_TOKEN_EXPIRE_MINUTES=10080

# ------------------------------------------------------------------------------
# REDIS PASSWORD (Generate with: openssl rand -hex 16)
# ------------------------------------------------------------------------------
REDIS_PASSWORD=<generate-with-openssl-rand-hex-16>

# ------------------------------------------------------------------------------
# DOMAIN AND CORS SETTINGS
# ------------------------------------------------------------------------------
ALLOWED_ORIGINS=https://clarion.clearpathtx.com,http://localhost:3000

# ------------------------------------------------------------------------------
# ANTHROPIC API
# ------------------------------------------------------------------------------
ANTHROPIC_API_KEY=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
ANTHROPIC_MODEL=claude-sonnet-4-5-20250929
ANTHROPIC_MAX_TOKENS=4096

# ------------------------------------------------------------------------------
# EMAIL/SMTP SETTINGS
# ------------------------------------------------------------------------------
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USER=login@clearpathtx.com
SMTP_PASSWORD=apnzdgqodydzfhxl
FROM_EMAIL=noreply@clearpathtx.com
FROM_NAME=ClearPath Analytics

# ------------------------------------------------------------------------------
# APPLICATION SETTINGS
# ------------------------------------------------------------------------------
APP_VERSION=0.1.0
ENVIRONMENT=production
LOG_LEVEL=INFO
```

**Save and exit** (`Ctrl+X`, then `Y`, then `Enter`)

### Step 3: Generate Redis Password

```bash
# Generate Redis password
openssl rand -hex 16

# Add the output to .env file:
nano .env
# Update: REDIS_PASSWORD=<paste-generated-password>
```

### Step 4: Build and Start Services

```bash
cd /opt/clearpath-ml-analytics

# Build Docker images
docker-compose -f docker-compose.prod.yml build

# Start services in detached mode
docker-compose -f docker-compose.prod.yml up -d

# Check service status
docker-compose -f docker-compose.prod.yml ps

# View logs
docker-compose -f docker-compose.prod.yml logs --tail=50 --follow
```

### Step 5: Run Database Migrations

```bash
# Run Alembic migrations
docker-compose -f docker-compose.prod.yml exec backend alembic upgrade head

# Verify migration
docker-compose -f docker-compose.prod.yml exec backend alembic current
```

### Step 6: Create Admin User

```bash
# Create admin user directly via Python
docker-compose -f docker-compose.prod.yml exec backend python -c "
from app.db.session import get_app_db
from app.models.sqlalchemy_models import User
from app.core.security import get_password_hash

db = next(get_app_db())
admin = User(
    email='admin@clearpathtx.com',
    full_name='Admin User',
    hashed_password=get_password_hash('ChangeMe123!'),
    is_active=True,
    role='admin'
)
db.add(admin)
db.commit()
print('✅ Admin user created!')
"
```

### Step 7: Configure Nginx (On EC2)

If not using ALB, configure nginx on EC2 for SSL:

```bash
# Install nginx
sudo apt install -y nginx certbot python3-certbot-nginx

# Create nginx config
sudo nano /etc/nginx/sites-available/clearpath
```

**Nginx Configuration:**

```nginx
# Redirect HTTP to HTTPS
server {
    listen 80;
    server_name clarion.clearpathtx.com;
    return 301 https://$server_name$request_uri;
}

# HTTPS server
server {
    listen 443 ssl http2;
    server_name clarion.clearpathtx.com;

    # SSL Configuration (Certbot will add this)
    # ssl_certificate /etc/letsencrypt/live/clarion.clearpathtx.com/fullchain.pem;
    # ssl_certificate_key /etc/letsencrypt/live/clarion.clearpathtx.com/privkey.pem;

    # Security headers
    add_header X-Content-Type-Options nosniff;
    add_header X-Frame-Options SAMEORIGIN;
    add_header X-XSS-Protection "1; mode=block";

    # Frontend (React app served by nginx container)
    location / {
        proxy_pass http://localhost:80;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection 'upgrade';
        proxy_set_header Host $host;
        proxy_cache_bypass $http_upgrade;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }

    # Backend API
    location /api {
        proxy_pass http://localhost:8000;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }

    # API Docs
    location /docs {
        proxy_pass http://localhost:8000/docs;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
    }

    # WebSocket support (if needed)
    location /ws {
        proxy_pass http://localhost:8000;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_set_header Host $host;
    }
}
```

**Enable site and obtain SSL:**

```bash
# Enable site
sudo ln -s /etc/nginx/sites-available/clearpath /etc/nginx/sites-enabled/

# Test configuration
sudo nginx -t

# Obtain SSL certificate
sudo certbot --nginx -d clarion.clearpathtx.com

# Auto-renewal is set up automatically
sudo certbot renew --dry-run

# Start nginx
sudo systemctl enable nginx
sudo systemctl restart nginx
```

### Step 8: Verify Deployment

```bash
# Check all services are running
docker-compose -f docker-compose.prod.yml ps

# Test backend health
curl http://localhost:8000/health

# Test frontend
curl http://localhost

# Check Celery workers
docker-compose -f docker-compose.prod.yml logs celery --tail=20
```

---

## CI/CD with GitHub Actions

Your repository already has GitHub Actions configured! Here's how to set it up:

### Step 1: Generate Deployment SSH Key

```bash
# On your LOCAL machine
ssh-keygen -t ed25519 -C "github-actions@clearpath" -f ~/.ssh/clearpath_github_deploy

# View private key (copy entire content)
cat ~/.ssh/clearpath_github_deploy

# View public key
cat ~/.ssh/clearpath_github_deploy.pub
```

### Step 2: Add Public Key to EC2 Server

```bash
# SSH into your EC2 instance
ssh -i ~/.ssh/clearpath-prod-key.pem ubuntu@<your-ec2-ip>

# Add the public key
echo "<paste-public-key-here>" >> ~/.ssh/authorized_keys
```

### Step 3: Configure GitHub Secrets

1. Go to your GitHub repository
2. **Settings** → **Secrets and variables** → **Actions**
3. Click **New repository secret**
4. Add these secrets:

| Secret Name | Value | Description |
|-------------|-------|-------------|
| `SSH_PRIVATE_KEY` | Content of `~/.ssh/clearpath_github_deploy` | Private key for deployment |
| `SERVER_HOST` | Your Elastic IP or domain | EC2 server address |
| `SERVER_USER` | `ubuntu` | EC2 SSH user |

### Step 4: Test Deployment

```bash
# Make a small change
echo "# Test" >> README.md

# Commit and push
git add README.md
git commit -m "Test CI/CD deployment"
git push origin main
```

### Step 5: Monitor Deployment

1. Go to **Actions** tab in GitHub
2. Watch the deployment workflow
3. Check for any errors
4. Verify at: `https://clarion.clearpathtx.com`

---

## Monitoring & Maintenance

### CloudWatch Logs Setup

```bash
# Install CloudWatch agent on EC2
wget https://s3.amazonaws.com/amazoncloudwatch-agent/ubuntu/amd64/latest/amazon-cloudwatch-agent.deb
sudo dpkg -i amazon-cloudwatch-agent.deb

# Configure IAM role for EC2 to push logs
# Go to EC2 → Actions → Security → Modify IAM role
# Attach: CloudWatchAgentServerPolicy
```

### View Application Logs

```bash
# All services
docker-compose -f docker-compose.prod.yml logs --tail=100 --follow

# Specific service
docker-compose -f docker-compose.prod.yml logs backend --tail=50 --follow
docker-compose -f docker-compose.prod.yml logs celery --tail=50 --follow
docker-compose -f docker-compose.prod.yml logs frontend --tail=50 --follow
```

### Health Checks

```bash
# Backend API
curl https://clarion.clearpathtx.com/api/health

# Frontend
curl https://clarion.clearpathtx.com

# Check container status
docker-compose -f docker-compose.prod.yml ps

# Resource usage
docker stats
```

### Backup Strategy

**Database (RDS)**:
- Automated daily backups (already enabled in RDS)
- Retention: 7 days
- Manual snapshots before major updates

**Application Data**:
```bash
# Backup Redis data
docker-compose -f docker-compose.prod.yml exec redis redis-cli --rdb /data/backup.rdb

# Copy to S3
aws s3 cp /path/to/backup.rdb s3://clearpath-backups/redis-$(date +%Y%m%d).rdb
```

### Updates and Maintenance

```bash
# SSH into server
ssh -i ~/.ssh/clearpath-prod-key.pem ubuntu@<server-ip>

cd /opt/clearpath-ml-analytics

# Pull latest code
git pull origin main

# Rebuild and restart
docker-compose -f docker-compose.prod.yml build
docker-compose -f docker-compose.prod.yml up -d

# Run migrations
docker-compose -f docker-compose.prod.yml exec backend alembic upgrade head

# Check status
docker-compose -f docker-compose.prod.yml ps
```

---

## Cost Optimization

### Current Monthly Costs (Estimate)

| Resource | Type | Monthly Cost |
|----------|------|--------------|
| EC2 t3.medium | On-Demand | ~$30 |
| EC2 t3.large | On-Demand | ~$60 |
| RDS PostgreSQL | db.t3.micro | ~$15-30 (existing) |
| Data Transfer | 100GB/month | ~$9 |
| Elastic IP | When attached | $0 |
| Route 53 | Hosted zone | $0.50 |
| **Total** | | **~$55-100/month** |

### Cost Savings Tips

1. **Use Reserved Instances**: Save 30-40% with 1-year commitment
2. **Auto-scaling**: Scale down during low traffic
3. **Use Spot Instances**: For Celery workers (70% savings)
4. **Optimize RDS**: Use Aurora Serverless if traffic is low
5. **CloudFront CDN**: Cache static assets

---

## Troubleshooting

### Issue: Cannot connect to RDS from EC2

**Solution**:
```bash
# Test connection
docker-compose -f docker-compose.prod.yml exec backend python -c "
from app.db.session import engine
print(engine.connect())
"

# Check security groups
# Ensure RDS SG allows inbound from EC2 SG on port 5432
```

### Issue: SSL certificate not working

**Solution**:
```bash
# Check certbot status
sudo certbot certificates

# Renew certificate
sudo certbot renew

# Check nginx error logs
sudo tail -f /var/log/nginx/error.log
```

### Issue: Docker out of disk space

**Solution**:
```bash
# Clean up unused images
docker system prune -af

# Check disk usage
df -h
docker system df
```

### Issue: Celery tasks not running

**Solution**:
```bash
# Check Celery logs
docker-compose -f docker-compose.prod.yml logs celery --tail=100

# Verify Redis connection
docker-compose -f docker-compose.prod.yml exec backend python -c "
import redis
r = redis.from_url('redis://:password@redis:6379/0')
print(r.ping())
"
```

---

## Quick Reference Commands

```bash
# SSH to server
ssh -i ~/.ssh/clearpath-prod-key.pem ubuntu@<server-ip>

# Navigate to app
cd /opt/clearpath-ml-analytics

# View logs
docker-compose -f docker-compose.prod.yml logs --follow

# Restart services
docker-compose -f docker-compose.prod.yml restart

# Update application
git pull && docker-compose -f docker-compose.prod.yml build && docker-compose -f docker-compose.prod.yml up -d

# Run migrations
docker-compose -f docker-compose.prod.yml exec backend alembic upgrade head

# Check status
docker-compose -f docker-compose.prod.yml ps
docker stats
```

---

## Security Checklist

- [ ] EC2 security group allows only necessary ports
- [ ] RDS security group allows only EC2 security group
- [ ] SSH key stored securely (not in repository)
- [ ] .env file not committed to git
- [ ] SSL certificate installed and auto-renewing
- [ ] Regular security updates scheduled
- [ ] CloudWatch monitoring enabled
- [ ] Backups configured and tested
- [ ] GitHub secrets properly configured
- [ ] IAM roles follow least privilege principle

---

## Next Steps

1. ✅ Complete EC2 setup
2. ✅ Deploy application
3. ✅ Configure DNS
4. ✅ Obtain SSL certificate
5. ✅ Set up CI/CD
6. ✅ Configure monitoring
7. ✅ Test all features
8. ✅ Create backup schedule

---

**Status**: Ready for AWS deployment
**Last Updated**: January 2025
**Support**: Check logs and troubleshooting section above
