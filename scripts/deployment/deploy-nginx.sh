#!/bin/bash
set -e

# Configuration - use arguments or defaults
AWS_HOST="${1:-}"
AWS_USER="${2:-ubuntu}"
SSH_KEY="${3:-$HOME/Documents/clearpath-prod-key.pem}"
REMOTE_DIR="${4:-/opt/clearpath-ml-analytics}"

# Validate required parameters
if [ -z "$AWS_HOST" ]; then
    echo "❌ Error: AWS host is required"
    echo ""
    echo "Usage: $0 <aws-host> [aws-user] [ssh-key] [remote-dir]"
    echo ""
    echo "Examples:"
    echo "  $0 <your-server-ip>  # Legacy EC2 - production now on ECS Fargate"
    echo "  $0 clarionlabs.ai ubuntu ~/.ssh/clearpath-prod-key.pem /opt/clearpath-ml-analytics"
    echo ""
    exit 1
fi

# Detect LOCAL_DIR (current script location)
LOCAL_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"

echo "🚀 Deploying nginx configuration to production..."
echo "Server: $AWS_HOST"
echo "Nginx config: $LOCAL_DIR/nginx/nginx.conf"
echo ""

# Verify nginx config exists
if [ ! -f "$LOCAL_DIR/nginx/nginx.conf" ]; then
    echo "❌ Error: Nginx config not found at $LOCAL_DIR/nginx/nginx.conf"
    exit 1
fi

# Verify SSH key exists
if [ ! -f "$SSH_KEY" ]; then
    echo "❌ Error: SSH key not found at $SSH_KEY"
    exit 1
fi

# Copy nginx config to production server
echo "📁 Copying nginx config..."
scp -i "$SSH_KEY" "$LOCAL_DIR/nginx/nginx.conf" "$AWS_USER@$AWS_HOST:$REMOTE_DIR/nginx/"

# SSH to production and restart nginx
echo "🔄 Restarting nginx container..."
ssh -i "$SSH_KEY" "$AWS_USER@$AWS_HOST" << ENDSSH
cd $REMOTE_DIR
docker-compose restart nginx
echo "⏳ Waiting for nginx to start..."
sleep 3
echo "📋 Nginx logs:"
docker-compose logs --tail=20 nginx
ENDSSH

echo ""
echo "✅ Nginx configuration deployed successfully!"
echo ""
echo "🧪 Testing endpoints:"
curl -sI http://$AWS_HOST/api/health | head -1
echo ""
echo "⏭️  Next: Run ./verify_deployment.sh to verify deployment"
echo ""
