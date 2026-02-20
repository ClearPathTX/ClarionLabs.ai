# AWS Quick Start - ClearPath ML Analytics

> **NOTE:** Production now runs on **AWS ECS Fargate** (cluster: `clearpath-prod`).
> Cluster ARN: `arn:aws:ecs:us-east-2:101248947959:cluster/clearpath-prod`
> The EC2 setup steps below are **legacy**. See [AWS_ECS_MIGRATION_PLAN.md](../aws-infrastructure/AWS_ECS_MIGRATION_PLAN.md) for ECS architecture.

Deploy ClearPath to AWS in under 30 minutes (legacy EC2 guide).

---

## Prerequisites

- ✅ AWS Account
- ✅ Domain name configured (clarionlabs.ai)
- ✅ AWS RDS already set up (you have this)
- ✅ GitHub repository access
- ✅ AWS CLI installed locally

---

## Step-by-Step Deployment (30 minutes)

### 1. Launch EC2 Instance (5 min)

```bash
# Log into AWS Console
# Navigate to EC2 → Launch Instance

# Configuration:
Name: clearpath-prod
AMI: Ubuntu 22.04 LTS
Instance Type: t3.medium (or t3.large for better performance)
Key Pair: Create new "clearpath-prod-key" and download
Storage: 30 GB gp3

# Security Group:
- SSH (22) from Your IP
- HTTP (80) from Anywhere
- HTTPS (443) from Anywhere

# Launch and note the public IP
```

### 2. Allocate Elastic IP (2 min)

```bash
# In AWS Console:
# EC2 → Elastic IPs → Allocate Elastic IP
# Actions → Associate Elastic IP → Select your instance
# Note: YOUR_ELASTIC_IP
```

### 3. Configure DNS (2 min)

```bash
# Route 53 → Hosted Zones → clearpathtx.com
# Create Record:
Name: clarion
Type: A
Value: <YOUR_ELASTIC_IP>
```

### 4. Update RDS Security Group (2 min)

```bash
# RDS → Databases → clarion-postgres → Security groups
# Edit Inbound Rules → Add Rule:
Type: PostgreSQL (5432)
Source: <EC2-Security-Group-ID>
```

### 5. SSH to Server & Install Docker (5 min)

```bash
# Set permissions on key
chmod 400 ~/Downloads/clearpath-prod-key.pem
mv ~/Downloads/clearpath-prod-key.pem ~/.ssh/

# SSH to server
ssh -i ~/.ssh/clearpath-prod-key.pem ubuntu@<YOUR_ELASTIC_IP>

# Install Docker
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker ubuntu

# Install Docker Compose
sudo curl -L "https://github.com/docker/compose/releases/download/v2.24.0/docker-compose-$(uname -s)-$(uname -m)" -o /usr/local/bin/docker-compose
sudo chmod +x /usr/local/bin/docker-compose

# Log out and back in
exit
ssh -i ~/.ssh/clearpath-prod-key.pem ubuntu@<YOUR_ELASTIC_IP>

# Verify
docker --version
docker-compose --version
```

### 6. Clone Repository (2 min)

```bash
# Create app directory
sudo mkdir -p /opt/clearpath-ml-analytics
sudo chown ubuntu:ubuntu /opt/clearpath-ml-analytics
cd /opt/clearpath-ml-analytics

# Clone repo (replace with your repo URL)
git clone https://github.com/yourusername/clearpath-ml-analytics.git .

# OR if private repo, set up deploy key first
```

### 7. Create .env File (3 min)

```bash
# Create .env from your local version
nano .env

# Paste your .env content (the one from your local machine)
# Make sure it has:
# - RDS credentials
# - Anthropic API key
# - Redis password
# - All other settings

# Save: Ctrl+X, Y, Enter
```

### 8. Deploy Application (5 min)

```bash
cd /opt/clearpath-ml-analytics

# Build and start
docker-compose -f docker-compose.prod.yml build
docker-compose -f docker-compose.prod.yml up -d

# Check status
docker-compose -f docker-compose.prod.yml ps

# View logs
docker-compose -f docker-compose.prod.yml logs --tail=50
```

### 9. Run Database Migrations (1 min)

```bash
# Run migrations
docker-compose -f docker-compose.prod.yml exec backend alembic upgrade head

# Create admin user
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

### 10. Set Up SSL & Nginx (5 min)

```bash
# Install nginx and certbot
sudo apt update
sudo apt install -y nginx certbot python3-certbot-nginx

# Create nginx config
sudo nano /etc/nginx/sites-available/clearpath

# Paste this config:
```

```nginx
server {
    listen 80;
    server_name clarionlabs.ai;
    return 301 https://$server_name$request_uri;
}

server {
    listen 443 ssl http2;
    server_name clarionlabs.ai;

    add_header X-Content-Type-Options nosniff;
    add_header X-Frame-Options SAMEORIGIN;
    add_header X-XSS-Protection "1; mode=block";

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

    location /api {
        proxy_pass http://localhost:8000;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }

    location /docs {
        proxy_pass http://localhost:8000/docs;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
    }
}
```

```bash
# Enable site
sudo ln -s /etc/nginx/sites-available/clearpath /etc/nginx/sites-enabled/
sudo nginx -t

# Get SSL certificate
sudo certbot --nginx -d clarionlabs.ai

# Start nginx
sudo systemctl enable nginx
sudo systemctl restart nginx
```

---

## Verify Deployment

### Test URLs:

✅ **Frontend**: https://clarionlabs.ai

✅ **API Docs**: https://clarionlabs.ai/api/docs

✅ **Health Check**: https://clarionlabs.ai/api/health

### Test Login:

```
Email: admin@clearpathtx.com
Password: ChangeMe123!
```

(Change password immediately after first login!)

---

## Set Up GitHub Actions CI/CD (Optional)

### 1. Generate SSH Key for GitHub

```bash
# On your local machine
ssh-keygen -t ed25519 -C "github-deploy" -f ~/.ssh/clearpath_github

# View private key
cat ~/.ssh/clearpath_github
# Copy entire output

# View public key
cat ~/.ssh/clearpath_github.pub
```

### 2. Add Public Key to EC2

```bash
# SSH to EC2
ssh -i ~/.ssh/clearpath-prod-key.pem ubuntu@<YOUR_ELASTIC_IP>

# Add public key
echo "<paste-public-key>" >> ~/.ssh/authorized_keys
```

### 3. Configure GitHub Secrets

Go to GitHub repo → Settings → Secrets and variables → Actions

Add these secrets:

| Secret | Value |
|--------|-------|
| `SSH_PRIVATE_KEY` | Content from `~/.ssh/clearpath_github` |
| `SERVER_HOST` | Your Elastic IP |
| `SERVER_USER` | `ubuntu` |

### 4. Test Deployment

```bash
# Make a change
git add .
git commit -m "Test deployment"
git push origin main

# Check Actions tab in GitHub
```

---

## Daily Operations

### View Logs

```bash
ssh -i ~/.ssh/clearpath-prod-key.pem ubuntu@<YOUR_ELASTIC_IP>
cd /opt/clearpath-ml-analytics
docker-compose -f docker-compose.prod.yml logs --tail=100 --follow
```

### Restart Services

```bash
docker-compose -f docker-compose.prod.yml restart
```

### Update Application

```bash
cd /opt/clearpath-ml-analytics
git pull origin main
docker-compose -f docker-compose.prod.yml build
docker-compose -f docker-compose.prod.yml up -d
```

### Check Service Status

```bash
docker-compose -f docker-compose.prod.yml ps
docker stats
```

---

## Troubleshooting

### Can't connect to RDS

```bash
# Check security group allows EC2 → RDS on port 5432
# Test connection:
docker-compose -f docker-compose.prod.yml exec backend python -c "from app.db.session import engine; print(engine.connect())"
```

### Services not starting

```bash
# Check logs
docker-compose -f docker-compose.prod.yml logs

# Check disk space
df -h

# Clean up
docker system prune -f
```

### SSL issues

```bash
# Check certificate
sudo certbot certificates

# Renew if needed
sudo certbot renew

# Check nginx
sudo nginx -t
sudo systemctl restart nginx
```

---

## Cost Estimate

| Resource | Monthly Cost |
|----------|--------------|
| EC2 t3.medium | ~$30 |
| RDS (existing) | ~$15-30 |
| Data Transfer | ~$9 |
| **Total** | **~$55/month** |

---

## Next Steps

- ✅ Change admin password
- ✅ Test all features
- ✅ Set up monitoring (CloudWatch)
- ✅ Configure backups
- ✅ Set up CI/CD (optional)
- ✅ Add more users

---

## Support

**Full Documentation**: [docs/AWS_DEPLOYMENT_GUIDE.md](docs/AWS_DEPLOYMENT_GUIDE.md)

**GitHub Actions Setup**: [docs/GITHUB_SECRETS_SETUP.md](docs/GITHUB_SECRETS_SETUP.md)

**Quick Commands**: See "Daily Operations" section above

---

**Status**: ✅ Ready for deployment
**Deployment Time**: ~30 minutes
**Difficulty**: Intermediate
