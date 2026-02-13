# ClearPath ML Analytics - AWS Deployment Status

**Deployment Date:** February 2026 (migrated from EC2 to ECS Fargate)
**Status:** ✅ **LIVE ON AWS ECS FARGATE**

---

## 🌐 Production URLs

### Main Application
- **Frontend:** https://www.clarionlabs.ai/
- **Login Page:** https://www.clarionlabs.ai/login
- **Dashboard:** https://www.clarionlabs.ai/home

### API Endpoints
- **API Health:** https://www.clarionlabs.ai/health
- **API Docs:** https://www.clarionlabs.ai/docs
- **Database Health:** https://www.clarionlabs.ai/database/health
- **LLM Health:** https://www.clarionlabs.ai/llm/health

---

## 🖥️ AWS Infrastructure

| Component | Details |
|-----------|---------|
| **Platform** | AWS ECS Fargate |
| **Cluster ARN** | `arn:aws:ecs:us-east-2:101248947959:cluster/clearpath-prod` |
| **Region** | us-east-2 (Ohio) |
| **Load Balancer** | AWS ALB with ACM SSL |
| **Domain** | clarionlabs.ai / www.clarionlabs.ai |
| **VPC** | vpc-0f8a106444adaf243 |

---

## 🐳 ECS Services Status

All ECS Fargate services running in cluster `clearpath-prod`:

| Service | Task Definition | Status | Health |
|---------|----------------|--------|--------|
| **clearpath-backend** | Backend + Nginx sidecar | ✅ Running | Healthy |
| **clearpath-frontend** | React SPA (nginx) | ✅ Running | Healthy |
| **clearpath-celery** | Celery Workers (x2) | ✅ Running | Running |
| **clearpath-celery-beat** | Celery Beat Scheduler | ✅ Running | Running |

Redis is managed via **AWS ElastiCache**. ML models stored on **AWS EFS**.

---

## ✅ Service Health Checks

All critical services are operational:

- ✅ **Backend API:** Healthy
- ✅ **Database Connection:** Connected
- ✅ **LLM Service (Claude):** Healthy
- ✅ **Frontend:** Serving correctly
- ✅ **Redis Cache:** Healthy

---

## 📂 ECS Architecture

```
AWS ECS Fargate Cluster: clearpath-prod
├── Service: clearpath-backend     # Nginx sidecar + FastAPI backend
├── Service: clearpath-frontend    # React SPA (nginx:alpine)
├── Service: clearpath-celery      # Celery workers (x2 tasks)
├── Service: clearpath-celery-beat # Celery Beat scheduler (1 task)
│
├── AWS ALB                        # Load balancer + ACM SSL
├── AWS ElastiCache                # Redis (managed)
├── AWS EFS                        # ML model storage (persistent)
├── AWS RDS PostgreSQL             # Database (clarion_postgres)
├── AWS ECR                        # Container image registry
├── AWS Secrets Manager            # Environment secrets
└── AWS CloudWatch                 # Logs & monitoring
```

---

## 🔐 Infrastructure Status

### SSL Certificate
- ✅ **AWS ACM** auto-renewing certificate on ALB for `clarionlabs.ai` + `*.clarionlabs.ai`

### Domain
- ✅ **Route 53** A record (Alias) pointing to ALB

### Monitoring & Alerts
- [ ] Set up CloudWatch alarms
- [ ] Configure health check notifications
- [ ] Set up uptime monitoring (UptimeRobot, Pingdom)
- [ ] Enable AWS GuardDuty
- [ ] Set up WAF (Web Application Firewall)

---

## 🔧 Useful Commands

### View Logs (CloudWatch)
```bash
# Backend logs
aws logs tail /ecs/clearpath-backend --follow --region us-east-2

# Celery worker logs
aws logs tail /ecs/clearpath-celery --follow --region us-east-2

# Nginx logs
aws logs tail /ecs/clearpath-nginx --follow --region us-east-2
```

### Check Service Status
```bash
# List all services in cluster
aws ecs list-services --cluster clearpath-prod --region us-east-2

# Describe a service
aws ecs describe-services --cluster clearpath-prod --services clearpath-backend --region us-east-2
```

### Restart / Redeploy Services
```bash
# Force new deployment (rolling restart)
aws ecs update-service --cluster clearpath-prod --service clearpath-backend --force-new-deployment --region us-east-2

# Restart celery workers
aws ecs update-service --cluster clearpath-prod --service clearpath-celery --force-new-deployment --region us-east-2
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

### Check Service Health
```bash
curl https://www.clarionlabs.ai/health
curl https://www.clarionlabs.ai/database/health
curl https://www.clarionlabs.ai/llm/health
```

### If Services Are Down
1. Check ECS service status: `aws ecs describe-services --cluster clearpath-prod --services clearpath-backend --region us-east-2`
2. View CloudWatch logs: `aws logs tail /ecs/clearpath-backend --follow --region us-east-2`
3. Force redeploy: `aws ecs update-service --cluster clearpath-prod --service clearpath-backend --force-new-deployment`

### Common Issues

**Frontend not loading:**
```bash
aws ecs update-service --cluster clearpath-prod --service clearpath-frontend --force-new-deployment
```

**Backend API errors:**
```bash
# Check CloudWatch logs for errors
aws logs tail /ecs/clearpath-backend --follow --filter-pattern "ERROR" --region us-east-2
```

**Database connection issues:**
```bash
# Check RDS status in AWS Console
# Verify ECS security group allows outbound to RDS on port 5432
```

---

## 📞 Contact

For deployment issues, contact your DevOps team or refer to:
- GitHub Issues: [Your repo URL]
- Documentation: `/docs` folder
- AWS Console: https://console.aws.amazon.com/ecs/v2/clusters/clearpath-prod

---

**Last Updated:** February 12, 2026
**Platform:** AWS ECS Fargate (cluster: `clearpath-prod`)
**Version:** 0.1.0
