# Multi-stage build for React frontend
FROM node:20-alpine as builder

WORKDIR /app

# Accept build arguments for Vite environment variables
ARG VITE_API_URL=http://localhost:8000
ARG VITE_API_KEY=clearpath-ml-dev-key-2024
ARG VITE_STRIPE_PUBLISHABLE_KEY=
# DIALER_MODE: "ctm" (CtmPhoneWidget, default) or "standalone" (Twilio
# Voice SDK direct bridge). Defaults to ctm for safe production builds;
# docker-compose.yml passes VITE_DIALER_MODE=standalone for local dev
# so the Twilio Voice Device registers in the browser.
ARG VITE_DIALER_MODE=ctm

# Set environment variables for build
ENV VITE_API_URL=${VITE_API_URL}
ENV VITE_API_KEY=${VITE_API_KEY}
ENV VITE_STRIPE_PUBLISHABLE_KEY=${VITE_STRIPE_PUBLISHABLE_KEY}
ENV VITE_DIALER_MODE=${VITE_DIALER_MODE}

# Copy package files
COPY package*.json ./

# Install ALL dependencies (including devDependencies needed for build)
RUN npm ci

# Copy source code
COPY . .

# Build the application
RUN npm run build

# Production stage with Nginx
FROM nginx:alpine

# Copy built assets from builder
COPY --from=builder /app/dist /usr/share/nginx/html

# Copy custom nginx config
COPY nginx.conf /etc/nginx/conf.d/default.conf

# Expose port
EXPOSE 80

# Health check
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
    CMD wget --no-verbose --tries=1 --spider http://127.0.0.1/health || exit 1

# Start nginx
CMD ["nginx", "-g", "daemon off;"]
