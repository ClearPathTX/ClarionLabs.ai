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
 * - Production: Use environment variable or window.location.origin
 * - Local Docker: http://localhost:8000 (when running on port 3001)
 */
const getApiBaseUrl = () => {
  // Check if we're running in local Docker (port 3001, 3002) or local preview (5175, 5174, 5173)
  const port = window.location.port;
  if (port === '3001' || port === '3002' || port === '5173' || port === '5174' || port === '5175') {
    return 'http://localhost:8000';
  }

  // Production build
  if (isProduction) {
    return window.location.origin;
  }

  // Development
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
export const APP_NAME = 'ClearPath ML Analytics';

/**
 * Enable debug logging
 */
export const DEBUG = isDevelopment;

// Log configuration in development
if (DEBUG) {
  console.log('🔧 App Configuration:', {
    API_BASE_URL,
    API_URL,
    IS_PRODUCTION,
    IS_DEVELOPMENT,
    APP_VERSION,
  });
}
