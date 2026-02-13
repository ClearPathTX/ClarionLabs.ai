# Quick Deploy Cheat Sheet

> **NOTE:** Production now runs on **AWS ECS Fargate** (cluster: `clearpath-prod`).
> Cluster ARN: `arn:aws:ecs:us-east-2:101248947959:cluster/clearpath-prod`
> This guide is retained for local Docker development reference.

**Get ClearPath to production in 30 minutes (legacy - now on ECS Fargate).**

---

## Pre-Flight Checklist

```bash
□ Server ready (AWS ECS Fargate - cluster: clearpath-prod)
□ Domain purchased and DNS configured
□ .env file configured with production values
□ Docker installed on server
□ SSH access to server working
```

---

## 1. Server Setup (5 minutes)

```bash
# Connect to server
ssh ubuntu@your-server-ip

# Install Docker
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker ubuntu

# Install Docker Compose
sudo curl -L "https://github.com/docker/compose/releases/latest/download/docker-compose-$(uname -s)-$(uname -m)" -o /usr/local/bin/docker-compose
sudo chmod +x /usr/local/bin/docker-compose

# Logout and back in
exit
ssh ubuntu@your-server-ip
```

---

## 2. Clone & Configure (5 minutes)

```bash
# Create directory
sudo mkdir -p /opt/clearpath-ml-analytics
sudo chown $USER:$USER /opt/clearpath-ml-analytics

# Clone
cd /opt/clearpath-ml-analytics
git clone https://github.com/YOUR_USERNAME/clearpath-ml-analytics.git .

# Configure
cp .env.example .env
nano .env
```

**Update these in .env:**
```bash
SECRET_KEY=$(openssl rand -hex 32)
ALLOWED_ORIGINS=https://yourdomain.com
ENVIRONMENT=production
POSTGRES_PASSWORD=your-password
APP_DB_PASSWORD=your-password
ANTHROPIC_API_KEY=your-key
```

---

## 3. Deploy (5 minutes)

```bash
# Build and start
docker-compose -f docker-compose.prod.yml up -d --build

# Wait 30 seconds for startup
sleep 30

# Run migrations
docker-compose -f docker-compose.prod.yml exec backend alembic upgrade head

# Check health
curl http://localhost:8000/health
```

**Expected output:**
```json
{"status": "healthy", "checks": {"database": "healthy"}}
```

---

## 4. SSL Setup (10 minutes)

```bash
# Install Certbot
sudo apt-get update
sudo apt-get install -y certbot python3-certbot-nginx

# Get certificate
sudo certbot certonly --standalone -d yourdomain.com -d www.yourdomain.com

# Copy certificates
sudo mkdir -p /opt/clearpath-ml-analytics/nginx/ssl
sudo cp /etc/letsencrypt/live/yourdomain.com/fullchain.pem /opt/clearpath-ml-analytics/nginx/ssl/
sudo cp /etc/letsencrypt/live/yourdomain.com/privkey.pem /opt/clearpath-ml-analytics/nginx/ssl/
sudo chown -R $USER:$USER /opt/clearpath-ml-analytics/nginx/ssl

# Create nginx config
mkdir -p nginx
nano nginx/nginx.conf
```

**Paste this config** (update `yourdomain.com`):

```nginx
events { worker_connections 1024; }
http {
    upstream backend { server backend:8000; }
    upstream frontend { server frontend:80; }

    server {
        listen 80;
        server_name yourdomain.com www.yourdomain.com;
        return 301 https://$server_name$request_uri;
    }

    server {
        listen 443 ssl http2;
        server_name yourdomain.com www.yourdomain.com;

        ssl_certificate /etc/nginx/ssl/fullchain.pem;
        ssl_certificate_key /etc/nginx/ssl/privkey.pem;

        location /api/ {
            proxy_pass http://backend;
            proxy_set_header Host $host;
            proxy_set_header X-Real-IP $remote_addr;
        }

        location /health {
            proxy_pass http://backend/health;
        }

        location /docs {
            proxy_pass http://backend/docs;
        }

        location / {
            proxy_pass http://frontend;
            proxy_set_header Host $host;
        }
    }
}
```

**Restart:**
```bash
docker-compose -f docker-compose.prod.yml restart nginx
```

---

## 5. Verify (5 minutes)

```bash
# Health check
curl https://yourdomain.com/health

# API docs
curl https://yourdomain.com/docs

# Frontend
curl https://yourdomain.com/

# Check logs
docker-compose -f docker-compose.prod.yml logs --tail=50
```

**Visit in browser:**
- https://yourdomain.com
- https://yourdomain.com/docs

---

## Common Commands

```bash
# View logs
docker-compose -f docker-compose.prod.yml logs -f

# Restart service
docker-compose -f docker-compose.prod.yml restart backend

# Stop all
docker-compose -f docker-compose.prod.yml down

# Start all
docker-compose -f docker-compose.prod.yml up -d

# Update code
git pull origin main
docker-compose -f docker-compose.prod.yml up -d --build

# Database migrations
docker-compose -f docker-compose.prod.yml exec backend alembic upgrade head
```

---

## Troubleshooting

### Port 80/443 already in use
```bash
sudo lsof -i :80
sudo kill <PID>
```

### Can't connect to database
```bash
# Test connection
docker-compose -f docker-compose.prod.yml exec backend python -c "from app.db.session import get_marketing_db; db=next(get_marketing_db()); print('Connected!')"
```

### SSL certificate failed
```bash
# Stop nginx
docker-compose -f docker-compose.prod.yml stop nginx

# Get certificate
sudo certbot certonly --standalone -d yourdomain.com

# Start nginx
docker-compose -f docker-compose.prod.yml start nginx
```

### Out of memory
```bash
docker-compose -f docker-compose.prod.yml restart
docker system prune -a
```

---

## Production Checklist

After deployment, verify:

- [ ] https://yourdomain.com loads
- [ ] Health check returns healthy
- [ ] Can login with test user
- [ ] SSL certificate is valid (green padlock)
- [ ] API docs accessible at /docs
- [ ] No errors in logs
- [ ] Database queries work

---

## Next Steps

1. **Set up monitoring** - Get alerts when things break
2. **Configure backups** - Automated daily backups
3. **Add rate limiting** - Protect API from abuse
4. **Load test** - Ensure it can handle traffic

---

## Full Documentation

For detailed guides:
- [Production Deployment Guide](docs/PRODUCTION_DEPLOYMENT_GUIDE.md)
- [Docker Quick Start](docs/DOCKER_QUICKSTART.md)
- [Production Ready Summary](PRODUCTION_READY_SUMMARY.md)

---

**🎉 You're live!** Share your app with clients and enjoy! 🚀
