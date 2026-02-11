# ClearPath ML Analytics - AWS Deployment Status

**Deployment Date:** December 15, 2025
**Status:** ✅ **LIVE AND OPERATIONAL**

---

## 🌐 Production URLs

### Main Application
- **Frontend:** http://18.188.30.46/
- **Login Page:** http://18.188.30.46/login
- **Dashboard:** http://18.188.30.46/home

### API Endpoints
- **API Health:** http://18.188.30.46/api/health
- **API Docs:** http://18.188.30.46/docs
- **Database Health:** http://18.188.30.46/database/health
- **LLM Health:** http://18.188.30.46/llm/health

---

## 🖥️ AWS Infrastructure

| Component | Details |
|-----------|---------|
| **Region** | us-east-2 (Ohio) |
| **Instance ID** | i-06a9e44306bdcfe66 |
| **Instance Type** | t3.medium (2 vCPUs, 4 GB RAM) |
| **Public IP** | 18.188.30.46 |
| **Hostname** | ec2-3-15-24-114.us-east-2.compute.amazonaws.com |
| **Launch Date** | November 7, 2024 |
| **VPC** | vpc-0f8a106444adaf243 |
| **Subnet** | subnet-0fd6dc602d3aa440e |

---

## 🐳 Docker Containers Status

All containers are running and healthy:

| Container | Status | Port | Health |
|-----------|--------|------|--------|
| **clearpath-backend** | ✅ Running | 8000 | Healthy |
| **clearpath-frontend** | ✅ Running | 80 | Running* |
| **clearpath-celery** | ✅ Running | - | Running |
| **clearpath-redis** | ✅ Running | 6379 | Healthy |

\* Frontend health check may show as unhealthy but is serving correctly

---

## ✅ Service Health Checks

All critical services are operational:

- ✅ **Backend API:** Healthy
- ✅ **Database Connection:** Connected
- ✅ **LLM Service (Claude):** Healthy
- ✅ **Frontend:** Serving correctly
- ✅ **Redis Cache:** Healthy

---

## 📂 Deployment Structure

```
/opt/clearpath-ml-analytics/
├── app/                      # FastAPI backend
├── Front_End_UI/             # React frontend
├── nginx/                    # Nginx configuration
├── docker-compose.yml        # Container orchestration
├── Dockerfile               # Backend container
└── logs/                    # Application logs
```

---

## 🔐 Next Steps for Production

### 1. SSL Certificate (HTTPS)

You have 3 options:

#### **Option A: Let's Encrypt (Free)**
```bash
# SSH into server
ssh -i ~/Documents/clearpath-prod-key.pem ubuntu@18.188.30.46

# Install Certbot
sudo snap install --classic certbot

# Get certificate (replace with your domain)
sudo certbot --nginx -d yourdomain.com -d www.yourdomain.com
```

#### **Option B: AWS Certificate Manager + Load Balancer**
- Request certificate in ACM
- Create Application Load Balancer
- Attach certificate to ALB
- Point domain to ALB
- Cost: ~$16/month for ALB

#### **Option C: CloudFront + ACM**
- Request certificate in ACM (us-east-1 region required)
- Create CloudFront distribution
- Point domain to CloudFront
- Free tier eligible

### 2. Domain Setup

1. **Purchase domain** from Namecheap, GoDaddy, Route 53, etc.
2. **Add DNS A Record:**
   ```
   Type: A
   Name: @ (or subdomain like 'app')
   Value: 18.188.30.46
   TTL: 3600
   ```
3. **Wait for DNS propagation** (5-30 minutes)

### 3. Security Hardening

- [ ] Set up AWS Security Groups (restrict ports)
- [ ] Enable CloudWatch monitoring
- [ ] Set up automated backups
- [ ] Configure log rotation
- [ ] Enable AWS GuardDuty
- [ ] Set up WAF (Web Application Firewall)

### 4. Monitoring & Alerts

- [ ] Set up CloudWatch alarms
- [ ] Configure health check notifications
- [ ] Set up uptime monitoring (UptimeRobot, Pingdom)
- [ ] Enable container logs export

---

## 🔧 Useful Commands

### SSH Access
```bash
ssh -i ~/Documents/clearpath-prod-key.pem ubuntu@18.188.30.46
```

### View Logs
```bash
# Backend logs
ssh -i ~/Documents/clearpath-prod-key.pem ubuntu@18.188.30.46 \
  'cd /opt/clearpath-ml-analytics && docker-compose logs -f backend'

# Frontend logs
ssh -i ~/Documents/clearpath-prod-key.pem ubuntu@18.188.30.46 \
  'cd /opt/clearpath-ml-analytics && docker-compose logs -f frontend'

# All logs
ssh -i ~/Documents/clearpath-prod-key.pem ubuntu@18.188.30.46 \
  'cd /opt/clearpath-ml-analytics && docker-compose logs -f'
```

### Restart Services
```bash
# Restart all containers
ssh -i ~/Documents/clearpath-prod-key.pem ubuntu@18.188.30.46 \
  'cd /opt/clearpath-ml-analytics && docker-compose restart'

# Restart specific service
ssh -i ~/Documents/clearpath-prod-key.pem ubuntu@18.188.30.46 \
  'cd /opt/clearpath-ml-analytics && docker-compose restart backend'
```

### Redeploy
```bash
# From local machine
./scripts/deployment/deploy-to-aws-complete.sh 18.188.30.46
```

---

## 📊 Current Features Deployed

- ✅ User Authentication & Authorization
- ✅ AI Marketing Analyst (Claude-powered)
- ✅ Campaign Dashboard & Analytics
- ✅ Database Explorer
- ✅ CRM Integration
- ✅ Call Tracking Analytics
- ✅ Keyword Performance Analysis
- ✅ Recommendations System
- ✅ Conversation History
- ✅ Blog Post Generator
- ✅ Google Ads Integration
- ✅ Lead Prospector

---

## 🆘 Support & Troubleshooting

### Check Service Status
```bash
curl http://18.188.30.46/health
curl http://18.188.30.46/api/health
curl http://18.188.30.46/database/health
curl http://18.188.30.46/llm/health
```

### If Services Are Down
1. SSH into server
2. Check container status: `docker-compose ps`
3. View logs: `docker-compose logs -f`
4. Restart: `docker-compose restart`

### Common Issues

**Frontend not loading:**
```bash
docker-compose restart frontend
```

**Backend API errors:**
```bash
# Check environment variables
docker-compose exec backend env | grep -E "POSTGRES|ANTHROPIC|SECRET"

# Restart backend
docker-compose restart backend
```

**Database connection issues:**
```bash
# Check database connectivity
docker-compose exec backend python -c "from app.db.session import get_marketing_db; next(get_marketing_db())"
```

---

## 📞 Contact

For deployment issues, contact your DevOps team or refer to:
- GitHub Issues: [Your repo URL]
- Documentation: `/docs` folder
- AWS Console: https://console.aws.amazon.com/ec2/

---

**Last Updated:** December 15, 2025
**Deployed By:** Automated deployment script
**Version:** 0.1.0
