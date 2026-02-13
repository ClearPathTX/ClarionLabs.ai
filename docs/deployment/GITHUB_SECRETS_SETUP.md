# GitHub Secrets Setup for CI/CD

> **NOTE:** Production now runs on **AWS ECS Fargate** (cluster: `clearpath-prod`).
> SSH-based deployment secrets below are **legacy**. For ECS, use ECR image push + ECS service update.

This guide shows how to configure GitHub secrets for the CI/CD pipeline.

---

## Required Secrets

To enable automatic deployments, you need to set up these secrets in your GitHub repository.

### How to Add Secrets

1. Go to your GitHub repository
2. Click **Settings** → **Secrets and variables** → **Actions**
3. Click **New repository secret**
4. Add each secret below

---

## Deployment Secrets

### `SSH_PRIVATE_KEY`

Your SSH private key for connecting to the production server.

**Generate new SSH key:**

```bash
# On your local machine
ssh-keygen -t ed25519 -C "github-actions@clearpath" -f ~/.ssh/clearpath_deploy

# Copy private key
cat ~/.ssh/clearpath_deploy

# Copy this entire output to GitHub secret
```

**Add public key to server:**

```bash
# Copy public key
cat ~/.ssh/clearpath_deploy.pub

# On your production server
echo "paste-public-key-here" >> ~/.ssh/authorized_keys
```

---

### `SERVER_HOST`

Your production server IP address or domain.

**Value**: `52.123.45.67` or `yourdomain.com`

---

### `SERVER_USER`

SSH user for connecting to server.

**Value**: `ubuntu` (legacy EC2) - production now uses ECS Fargate

---

## Optional Secrets

### `ANTHROPIC_API_KEY`

Your Claude API key (if you want to run tests that use AI).

**Value**: `sk-ant-api03-...`

---

### `CODECOV_TOKEN`

Token for uploading test coverage to Codecov (optional).

**Get token:**
1. Go to https://codecov.io
2. Connect your GitHub repository
3. Copy the upload token

**Value**: Your Codecov token

---

## Environment-Specific Secrets

For production deployments, you may want to use GitHub Environments.

### Create Production Environment

1. Go to **Settings** → **Environments**
2. Click **New environment**
3. Name: `production`
4. Add protection rules:
   - ✅ Required reviewers (optional)
   - ✅ Wait timer (optional)
5. Add environment secrets:
   - All the secrets listed above
   - Plus any production-specific values

---

## Verify Setup

### Test SSH Connection

```bash
# On your local machine, test that the key works
ssh -i ~/.ssh/clearpath_deploy ubuntu@your-server-ip
```

### Test GitHub Actions

1. Make a small change to your code
2. Commit and push to `main` branch
3. Go to **Actions** tab in GitHub
4. Watch the workflow run
5. Check for any errors

---

## Security Best Practices

### Rotate Secrets Regularly

```bash
# Generate new SSH key every 90 days
ssh-keygen -t ed25519 -C "github-actions@clearpath-$(date +%Y%m)" -f ~/.ssh/clearpath_deploy_new

# Update on server
# Update in GitHub secrets
```

### Limit Secret Access

- Only add secrets that are absolutely necessary
- Use environment-specific secrets for production
- Never log secrets in your workflows
- Never commit secrets to git

### Audit Secret Usage

- Review **Settings** → **Secrets** regularly
- Check which workflows use which secrets
- Remove unused secrets

---

## Troubleshooting

### "Permission denied (publickey)" Error

**Problem**: SSH key not accepted

**Solution**:
1. Verify public key is in `~/.ssh/authorized_keys` on server
2. Check private key is correct in GitHub secret
3. Ensure no extra spaces or newlines in the secret

```bash
# Test SSH key locally
ssh -i ~/.ssh/clearpath_deploy -v ubuntu@your-server-ip
```

### "Host key verification failed" Error

**Problem**: Server not in known_hosts

**Solution**: The workflow automatically adds the server to known_hosts. If issues persist:

```bash
# Get server host key
ssh-keyscan -H your-server-ip

# Add this to workflow in deploy.yml (already done)
```

### Deployment Fails with "Connection refused"

**Problem**: Server is not reachable

**Solution**:
1. Check server is running
2. Verify security groups allow SSH (port 22)
3. Verify `SERVER_HOST` is correct
4. Test connection manually

---

## Example: Complete Secrets Setup

Here's what your secrets should look like:

| Secret Name | Example Value | Required |
|------------|---------------|----------|
| `SSH_PRIVATE_KEY` | `-----BEGIN OPENSSH PRIVATE KEY-----\n...` | ✅ Yes |
| `SERVER_HOST` | `52.123.45.67` | ✅ Yes |
| `SERVER_USER` | `ubuntu` | ✅ Yes |
| `ANTHROPIC_API_KEY` | `sk-ant-api03-...` | ⚠️ For tests |
| `CODECOV_TOKEN` | `a1b2c3d4-...` | ❌ Optional |

---

## Next Steps

After setting up secrets:

1. ✅ Push code to trigger CI/CD
2. ✅ Monitor **Actions** tab for workflow status
3. ✅ Verify deployment on your server
4. ✅ Check health endpoint: `https://yourdomain.com/health`

---

## Reference

- [GitHub Actions Secrets Documentation](https://docs.github.com/en/actions/security-guides/encrypted-secrets)
- [SSH Key Generation](https://docs.github.com/en/authentication/connecting-to-github-with-ssh/generating-a-new-ssh-key-and-adding-it-to-the-ssh-agent)
- [Production Deployment Guide](./PRODUCTION_DEPLOYMENT_GUIDE.md)
