# ClearPath ML Analytics - Production Deployment Guide

> **NOTE:** Production has been migrated to **AWS ECS Fargate** (cluster: `clearpath-prod`).
> Cluster ARN: `arn:aws:ecs:us-east-2:101248947959:cluster/clearpath-prod`
> See [AWS_ECS_MIGRATION_PLAN.md](../aws-infrastructure/AWS_ECS_MIGRATION_PLAN.md) for ECS architecture details.
> The EC2/DigitalOcean sections below are retained for historical reference.

---

## Table of Contents

1. [Prerequisites](#prerequisites)
2. [ECS Fargate Deployment (Current)](#ecs-fargate-deployment-current)
3. [AWS EC2 Deployment (Legacy)](#aws-ec2-deployment-legacy)
4. [DigitalOcean Deployment (Legacy)](#digitalocean-deployment-legacy)
5. [Domain & SSL Setup](#domain--ssl-setup)
6. [Environment Configuration](#environment-configuration)
7. [Deployment Steps](#deployment-steps)
8. [Monitoring & Maintenance](#monitoring--maintenance)
9. [Troubleshooting](#troubleshooting)

---

## Prerequisites

### What You Need

- [ ] A domain name (e.g., `yourdomain.com`)
- [ ] AWS Account (for EC2) OR DigitalOcean Account
- [ ] GitHub repository with your code
- [ ] PostgreSQL database on AWS RDS (already set up ✅)
- [ ] Anthropic API key for Claude AI
- [ ] SSH key pair for server access

### Local Setup

```bash
# Install Docker (if not already installed)
# macOS
brew install docker

# Ubuntu/Debian
curl -fsSL https://get.docker.com -o get-docker.sh
sudo sh get-docker.sh

# Install Docker Compose
sudo curl -L "https://github.com/docker/compose/releases/latest/download/docker-compose-$(uname -s)-$(uname -m)" -o /usr/local/bin/docker-compose
sudo chmod +x /usr/local/bin/docker-compose
```

---

## AWS EC2 Deployment

### Step 1: Launch EC2 Instance

**Recommended Instance Type**: `t3.medium` or `t3.large`
- **vCPUs**: 2-4
- **Memory**: 4-8 GB
- **Storage**: 30 GB SSD

**Launch Instance:**

1. Go to AWS Console → EC2 → Launch Instance
2. **Name**: `clearpath-production`
3. **AMI**: Ubuntu Server 22.04 LTS
4. **Instance Type**: `t3.medium`
5. **Key Pair**: Create new or select existing
6. **Network Settings**:
   - Allow SSH (port 22) from your IP
   - Allow HTTP (port 80) from anywhere
   - Allow HTTPS (port 443) from anywhere
7. **Storage**: 30 GB gp3
8. Click **Launch Instance**

### Step 2: Connect to Instance

```bash
# Save your key pair
chmod 400 your-key.pem

# Connect via SSH
ssh -i your-key.pem ubuntu@<your-ec2-public-ip>
```

### Step 3: Install Dependencies

```bash
# Update system
sudo apt-get update && sudo apt-get upgrade -y

# Install Docker
curl -fsSL https://get.docker.com -o get-docker.sh
sudo sh get-docker.sh
sudo usermod -aG docker ubuntu

# Install Docker Compose
sudo curl -L "https://github.com/docker/compose/releases/latest/download/docker-compose-$(uname -s)-$(uname -m)" -o /usr/local/bin/docker-compose
sudo chmod +x /usr/local/bin/docker-compose

# Install additional tools
sudo apt-get install -y git curl nginx certbot python3-certbot-nginx

# Log out and back in for Docker permissions
exit
```

### Step 4: Clone Repository

```bash
# Reconnect
ssh -i your-key.pem ubuntu@<your-ec2-public-ip>

# Create application directory
sudo mkdir -p /opt/clearpath-ml-analytics
sudo chown ubuntu:ubuntu /opt/clearpath-ml-analytics

# Clone your repository
cd /opt/clearpath-ml-analytics
git clone https://github.com/YOUR_USERNAME/clearpath-ml-analytics.git .

# Or if using SSH
git clone git@github.com:YOUR_USERNAME/clearpath-ml-analytics.git .
```

### Step 5: Configure Environment

```bash
# Create production .env file
cp .env.example .env
nano .env
```

**Update these critical values:**

```bash
# Database - Marketing Data
POSTGRES_SERVER=clarion-postgres.cnqa0yi2ao9u.us-east-2.rds.amazonaws.com
POSTGRES_USER=postgres
POSTGRES_PASSWORD=your-actual-password
POSTGRES_DB=clarion_postgres
POSTGRES_PORT=5432

# Database - Application Data
APP_DB_SERVER=clarion-postgres.cnqa0yi2ao9u.us-east-2.rds.amazonaws.com
APP_DB_USER=postgres
APP_DB_PASSWORD=your-actual-password
APP_DB_NAME=clearpath_app_db
APP_DB_PORT=5432

# Security - IMPORTANT!
SECRET_KEY=$(openssl rand -hex 32)  # Generate new key!
API_KEY=your-secure-api-key
ALLOWED_ORIGINS=https://yourdomain.com,https://www.yourdomain.com

# Redis
REDIS_URL=redis://redis:6379/0
REDIS_PASSWORD=your-secure-redis-password

# AI
ANTHROPIC_API_KEY=your-anthropic-api-key

# Environment
ENVIRONMENT=production
APP_VERSION=0.1.0
```

Save and exit (Ctrl+X, Y, Enter)

### Step 6: Deploy with Docker

```bash
# Build and start services
docker-compose -f docker-compose.prod.yml up -d --build

# Check status
docker-compose -f docker-compose.prod.yml ps

# View logs
docker-compose -f docker-compose.prod.yml logs -f
```

### Step 7: Configure Security Groups

**In AWS Console:**

1. Go to EC2 → Security Groups
2. Select your instance's security group
3. Add inbound rules:
   - **Type**: HTTP, **Port**: 80, **Source**: 0.0.0.0/0
   - **Type**: HTTPS, **Port**: 443, **Source**: 0.0.0.0/0
   - **Type**: SSH, **Port**: 22, **Source**: Your IP only

---

## DigitalOcean Deployment

### Step 1: Create Droplet

1. Go to DigitalOcean Console → Create → Droplets
2. **Choose Region**: Select closest to your users
3. **Choose Image**: Ubuntu 22.04 LTS
4. **Choose Size**:
   - **Basic Plan**: $24/month (2 vCPUs, 4 GB RAM)
   - **Premium**: $48/month (4 vCPUs, 8 GB RAM)
5. **Authentication**: SSH keys (recommended)
6. **Hostname**: `clearpath-production`
7. Click **Create Droplet**

### Step 2: Initial Server Setup

```bash
# Connect to droplet
ssh root@<your-droplet-ip>

# Create non-root user
adduser clearpath
usermod -aG sudo clearpath
usermod -aG docker clearpath

# Copy SSH keys
rsync --archive --chown=clearpath:clearpath ~/.ssh /home/clearpath

# Switch to new user
su - clearpath
```

### Step 3: Install Dependencies

```bash
# Update system
sudo apt-get update && sudo apt-get upgrade -y

# Install Docker
curl -fsSL https://get.docker.com -o get-docker.sh
sudo sh get-docker.sh

# Install Docker Compose
sudo curl -L "https://github.com/docker/compose/releases/latest/download/docker-compose-$(uname -s)-$(uname -m)" -o /usr/local/bin/docker-compose
sudo chmod +x /usr/local/bin/docker-compose

# Install additional tools
sudo apt-get install -y git curl nginx certbot python3-certbot-nginx ufw

# Configure firewall
sudo ufw allow OpenSSH
sudo ufw allow 'Nginx Full'
sudo ufw enable
```

### Step 4: Deploy Application

**Follow Steps 4-6 from AWS EC2 section** (they're identical)

---

## Domain & SSL Setup

### Step 1: Point Domain to Server

**Get your server's IP address:**

```bash
# AWS EC2
curl http://169.254.169.254/latest/meta-data/public-ipv4

# DigitalOcean
curl -4 icanhazip.com
```

**Update DNS Records** (in your domain registrar):

| Type | Name | Value | TTL |
|------|------|-------|-----|
| A | @ | `<your-server-ip>` | 3600 |
| A | www | `<your-server-ip>` | 3600 |

Wait 5-10 minutes for DNS propagation.

### Step 2: Install SSL Certificate (Let's Encrypt)

```bash
# Install Certbot
sudo apt-get install -y certbot python3-certbot-nginx

# Stop Docker nginx temporarily
docker-compose -f docker-compose.prod.yml stop nginx

# Obtain certificate
sudo certbot --nginx -d yourdomain.com -d www.yourdomain.com

# Follow prompts:
# - Enter email address
# - Agree to terms
# - Choose redirect HTTP to HTTPS (recommended)

# Restart services
docker-compose -f docker-compose.prod.yml up -d
```

### Step 3: Configure Nginx Reverse Proxy

Create `/opt/clearpath-ml-analytics/nginx/nginx.conf`:

```nginx
events {
    worker_connections 1024;
}

http {
    # Rate limiting
    limit_req_zone $binary_remote_addr zone=api_limit:10m rate=10r/s;
    limit_req_zone $binary_remote_addr zone=login_limit:10m rate=5r/m;

    # Upstream backend
    upstream backend {
        server backend:8000;
    }

    # Upstream frontend
    upstream frontend {
        server frontend:80;
    }

    # Redirect HTTP to HTTPS
    server {
        listen 80;
        server_name yourdomain.com www.yourdomain.com;
        return 301 https://$server_name$request_uri;
    }

    # HTTPS server
    server {
        listen 443 ssl http2;
        server_name yourdomain.com www.yourdomain.com;

        # SSL certificates (Let's Encrypt)
        ssl_certificate /etc/nginx/ssl/fullchain.pem;
        ssl_certificate_key /etc/nginx/ssl/privkey.pem;

        # SSL configuration
        ssl_protocols TLSv1.2 TLSv1.3;
        ssl_ciphers HIGH:!aNULL:!MD5;
        ssl_prefer_server_ciphers on;

        # Security headers
        add_header Strict-Transport-Security "max-age=31536000; includeSubDomains" always;
        add_header X-Frame-Options "SAMEORIGIN" always;
        add_header X-Content-Type-Options "nosniff" always;
        add_header X-XSS-Protection "1; mode=block" always;
        add_header Referrer-Policy "strict-origin-when-cross-origin" always;

        # API endpoints
        location /api/ {
            limit_req zone=api_limit burst=20 nodelay;
            proxy_pass http://backend;
            proxy_set_header Host $host;
            proxy_set_header X-Real-IP $remote_addr;
            proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
            proxy_set_header X-Forwarded-Proto $scheme;
            proxy_read_timeout 300s;
        }

        # Health check
        location /health {
            proxy_pass http://backend/health;
            access_log off;
        }

        # API docs
        location /docs {
            proxy_pass http://backend/docs;
        }

        # Frontend
        location / {
            proxy_pass http://frontend;
            proxy_set_header Host $host;
            proxy_set_header X-Real-IP $remote_addr;
            proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
            proxy_set_header X-Forwarded-Proto $scheme;
        }

        # Deny access to sensitive files
        location ~ /\.(?!well-known) {
            deny all;
        }
    }
}
```

**Create SSL directory and copy certificates:**

```bash
sudo mkdir -p /opt/clearpath-ml-analytics/nginx/ssl
sudo cp /etc/letsencrypt/live/yourdomain.com/fullchain.pem /opt/clearpath-ml-analytics/nginx/ssl/
sudo cp /etc/letsencrypt/live/yourdomain.com/privkey.pem /opt/clearpath-ml-analytics/nginx/ssl/
sudo chown -R ubuntu:ubuntu /opt/clearpath-ml-analytics/nginx/ssl
```

**Restart nginx:**

```bash
docker-compose -f docker-compose.prod.yml restart nginx
```

---

## Environment Configuration

### Production .env Checklist

**Critical Settings:**

- [ ] `SECRET_KEY` - Generate new: `openssl rand -hex 32`
- [ ] `ALLOWED_ORIGINS` - Set to your domain only
- [ ] `POSTGRES_PASSWORD` - Use strong password
- [ ] `APP_DB_PASSWORD` - Use strong password
- [ ] `REDIS_PASSWORD` - Generate new password
- [ ] `ANTHROPIC_API_KEY` - Your API key
- [ ] `ENVIRONMENT=production`

**Security Best Practices:**

```bash
# Generate secrets
openssl rand -hex 32  # For SECRET_KEY
openssl rand -base64 32  # For REDIS_PASSWORD
```

---

## Deployment Steps

### One-Time Setup

```bash
# 1. Clone repository
git clone https://github.com/YOUR_USERNAME/clearpath-ml-analytics.git
cd clearpath-ml-analytics

# 2. Configure environment
cp .env.example .env
nano .env  # Update with production values

# 3. Build and start
docker-compose -f docker-compose.prod.yml up -d --build

# 4. Run database migrations
docker-compose -f docker-compose.prod.yml exec backend alembic upgrade head

# 5. Create admin user
docker-compose -f docker-compose.prod.yml exec backend python scripts/create_test_user.py

# 6. Verify deployment
curl https://yourdomain.com/health
```

### Regular Deployments

```bash
# Pull latest code
git pull origin main

# Rebuild and restart
docker-compose -f docker-compose.prod.yml up -d --build

# Run migrations
docker-compose -f docker-compose.prod.yml exec backend alembic upgrade head

# Verify
curl https://yourdomain.com/health
```

### Zero-Downtime Deployment

```bash
# Pull latest code
git pull origin main

# Build new images
docker-compose -f docker-compose.prod.yml build

# Rolling restart (one service at a time)
docker-compose -f docker-compose.prod.yml up -d --no-deps backend
sleep 10
docker-compose -f docker-compose.prod.yml up -d --no-deps celery
sleep 10
docker-compose -f docker-compose.prod.yml up -d --no-deps frontend
```

---

## Monitoring & Maintenance

### View Logs

```bash
# All services
docker-compose -f docker-compose.prod.yml logs -f

# Specific service
docker-compose -f docker-compose.prod.yml logs -f backend

# Last 100 lines
docker-compose -f docker-compose.prod.yml logs --tail=100 backend
```

### Monitor Resources

```bash
# Container stats
docker stats

# Disk usage
df -h

# Memory usage
free -h

# System load
top
```

### Database Backups

```bash
# Create backup script
sudo nano /opt/clearpath-ml-analytics/scripts/backup_db.sh
```

```bash
#!/bin/bash
DATE=$(date +%Y%m%d_%H%M%S)
BACKUP_DIR="/opt/backups"
mkdir -p $BACKUP_DIR

# Backup both databases
docker-compose -f docker-compose.prod.yml exec -T backend pg_dump \
  -h $POSTGRES_SERVER \
  -U $POSTGRES_USER \
  -d $POSTGRES_DB \
  > $BACKUP_DIR/clarion_postgres_$DATE.sql

docker-compose -f docker-compose.prod.yml exec -T backend pg_dump \
  -h $APP_DB_SERVER \
  -U $APP_DB_USER \
  -d $APP_DB_NAME \
  > $BACKUP_DIR/clearpath_app_db_$DATE.sql

# Compress backups
gzip $BACKUP_DIR/*.sql

# Keep only last 7 days
find $BACKUP_DIR -name "*.gz" -mtime +7 -delete

echo "Backup completed: $DATE"
```

```bash
# Make executable
chmod +x /opt/clearpath-ml-analytics/scripts/backup_db.sh

# Add to crontab (daily at 2 AM)
crontab -e
0 2 * * * /opt/clearpath-ml-analytics/scripts/backup_db.sh >> /var/log/backup.log 2>&1
```

### SSL Certificate Renewal

```bash
# Certbot auto-renewal (already configured)
sudo certbot renew --dry-run

# Test renewal
sudo certbot renew

# Auto-renewal is configured via cron
sudo systemctl status certbot.timer
```

---

## Troubleshooting

### Service Won't Start

```bash
# Check logs
docker-compose -f docker-compose.prod.yml logs backend

# Check environment variables
docker-compose -f docker-compose.prod.yml config

# Restart service
docker-compose -f docker-compose.prod.yml restart backend
```

### Database Connection Failed

```bash
# Test database connectivity
docker-compose -f docker-compose.prod.yml exec backend python -c "
from app.db.session import get_marketing_db
db = next(get_marketing_db())
print('Database connected!')
"

# Check AWS RDS security group
# Ensure your EC2/Droplet IP is allowed
```

### High Memory Usage

```bash
# Check memory
free -h

# Restart services to clear memory
docker-compose -f docker-compose.prod.yml restart

# Or restart individual service
docker-compose -f docker-compose.prod.yml restart celery
```

### SSL Certificate Issues

```bash
# Renew certificate
sudo certbot renew --force-renewal

# Copy new certificates
sudo cp /etc/letsencrypt/live/yourdomain.com/fullchain.pem /opt/clearpath-ml-analytics/nginx/ssl/
sudo cp /etc/letsencrypt/live/yourdomain.com/privkey.pem /opt/clearpath-ml-analytics/nginx/ssl/

# Restart nginx
docker-compose -f docker-compose.prod.yml restart nginx
```

### Site Not Loading

```bash
# Check nginx status
docker-compose -f docker-compose.prod.yml ps nginx

# Check nginx logs
docker-compose -f docker-compose.prod.yml logs nginx

# Test nginx config
docker-compose -f docker-compose.prod.yml exec nginx nginx -t

# Check if port is listening
sudo netstat -tulpn | grep :443
```

---

## Next Steps

- [ ] Set up monitoring (Sentry, Datadog, etc.)
- [ ] Configure automated backups
- [ ] Set up log aggregation
- [ ] Implement rate limiting
- [ ] Configure alerts for downtime
- [ ] Set up CI/CD with GitHub Actions (already done ✅)
- [ ] Load test your application
- [ ] Create disaster recovery plan

---

## Support

For issues or questions:
- Check logs: `docker-compose logs -f`
- Review documentation in `/docs`
- Open GitHub issue
- Contact: mlwelbourn@gmail.com

**🎉 Congratulations! Your ClearPath ML Analytics platform is now live in production!**
