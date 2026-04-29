/**
 * Application Configuration
 * Manages API endpoints for different environments
 */

// Determine environment
const isDevelopment = import.meta.env.DEV;
const isProduction = import.meta.env.PROD;

/**
 * API Base URL
 * - Development: http://localhost:8000
 * - Production: VITE_API_URL (e.g. https://api.clarionlabs.ai)
 * - Local Docker: http://localhost:8000 (when running on port 3001)
 */
const getApiBaseUrl = () => {
  // Build-time env var takes priority (set by CI/CD for production/staging).
  // Empty string is intentional — means same-origin (nginx proxies to backend).
  const envUrl = import.meta.env.VITE_API_URL;
  if (envUrl !== undefined && envUrl !== null) {
    return envUrl;
  }

  // Dev mode: empty string = same-origin (requests proxied by Vite dev server)
  if (isDevelopment) {
    return '';
  }

  // Local development fallback (running backend locally)
  return 'http://localhost:8000';
};

export const API_BASE_URL = getApiBaseUrl();

/**
 * Full API URL with version
 */
export const API_URL = API_BASE_URL;

/**
 * Environment flag
 */
export const IS_PRODUCTION = isProduction;
export const IS_DEVELOPMENT = isDevelopment;

/**
 * App Version
 */
export const APP_VERSION = '0.1.0';

/**
 * App Name
 */
export const APP_NAME = 'ClarionLabs.AI';

/**
 * Enable debug logging
 */
export const DEBUG = isDevelopment;

// Log configuration in development
if (DEBUG) {
  console.log('[Config] App Configuration:', {
    API_BASE_URL,
    API_URL,
    IS_PRODUCTION,
    IS_DEVELOPMENT,
    APP_VERSION,
  });
}
