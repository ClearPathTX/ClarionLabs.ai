/**
 * Shared mock data and helpers for tests.
 * Mirrors the actual API response shapes from the backend.
 */

// ---------------------------------------------------------------------------
// Users
// ---------------------------------------------------------------------------
export const mockInternalUser = {
  id: 1,
  email: 'admin@clearpathtx.com',
  full_name: 'Test Admin',
  is_active: true,
  role: 'admin',
}

export const mockRepUser = {
  id: 2,
  email: 'rep@clearpathtx.com',
  full_name: 'Test Rep',
  is_active: true,
  role: 'rep',
}

export const mockRepAdminUser = {
  id: 3,
  email: 'repadmin@clearpathtx.com',
  full_name: 'Test Rep Admin',
  is_active: true,
  role: 'rep_admin',
}

export const mockClientUser = {
  id: 4,
  email: 'client@company.com',
  full_name: 'Test Client',
  is_active: true,
  role: 'client',
}

export const mockMediaGeneratorUser = {
  id: 5,
  email: 'media@clearpathtx.com',
  full_name: 'Media User',
  is_active: true,
  role: 'media_generator',
}

export const mockSaaSUser = {
  id: 10,
  email: 'saas@company.com',
  full_name: 'SaaS User',
  is_active: true,
  role: 'admin',
  company_name: 'Acme Corp',
  subscription_tier: 'professional',
  subscription_status: 'active',
}

// ---------------------------------------------------------------------------
// Login responses
// ---------------------------------------------------------------------------
export const mockInternalLoginResponse = {
  access_token: 'eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOjEsImVtYWlsIjoiYWRtaW5AY2xlYXJwYXRodHguY29tIiwiZXhwIjo5OTk5OTk5OTk5fQ.fake',
  token_type: 'bearer',
  user: mockInternalUser,
  user_type: 'internal' as const,
}

export const mockSaaSLoginResponse = {
  access_token: 'eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOjEwLCJ0eXBlIjoic2Fhc19hY2Nlc3MiLCJleHAiOjk5OTk5OTk5OTl9.fake',
  token_type: 'bearer',
  user: mockSaaSUser,
  user_type: 'saas' as const,
}

// ---------------------------------------------------------------------------
// JWT helpers
// ---------------------------------------------------------------------------

/** Build a fake JWT with a given payload (base64-encoded, not signed). */
export function buildFakeJWT(payload: Record<string, unknown>): string {
  const header = btoa(JSON.stringify({ alg: 'HS256', typ: 'JWT' }))
  const body = btoa(JSON.stringify(payload))
  return `${header}.${body}.fakesignature`
}

/** A valid internal token that expires far in the future. */
export const validInternalToken = buildFakeJWT({
  sub: 1,
  email: 'admin@clearpathtx.com',
  exp: 9999999999,
})

/** A valid SaaS token that expires far in the future. */
export const validSaaSToken = buildFakeJWT({
  sub: 10,
  type: 'saas_access',
  exp: 9999999999,
})

/** An expired token. */
export const expiredToken = buildFakeJWT({
  sub: 1,
  email: 'admin@clearpathtx.com',
  exp: 1000000000, // Jan 2001
})

// ---------------------------------------------------------------------------
// Fetch mock helper
// ---------------------------------------------------------------------------

/** Create a mock Response for global fetch. */
export function mockFetchResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}
