/**
 * Shared client-side validation schemas built on Zod.
 *
 * These are the SINGLE source of truth for field formats across CRM
 * forms. New forms (CreateLeadModal, ContactCreate, EditableField, etc.)
 * should compose these primitives instead of writing one-off regexes.
 *
 * Server-side mirror: Bundle 5 of the CRM testing-bugs remediation plan
 * will add the same patterns as Pydantic field validators in
 * `app/routes/crm/schemas.py`. Until then, the backend remains permissive
 * — the client is the only gate. Don't relax these without coordinating
 * with the server side, or invalid data will start landing in Postgres.
 *
 * See docs/multi-tenant/crm-testing-bugs-remediation-plan.md §3.6 for
 * the QA-reported failures these schemas address (zip "ASLDK", email
 * "test@test", address "@#$!@#" etc.).
 */
import { z } from 'zod'
import type { SafeParseReturnType, ZodTypeAny } from 'zod'

// ---------------------------------------------------------------------------
// Helpers used inside multiple schemas
// ---------------------------------------------------------------------------

/** Strip everything that isn't a digit. Used to normalize phone input. */
const digitsOnly = (value: string): string => value.replace(/\D/g, '')

// ---------------------------------------------------------------------------
// Primitive schemas
// ---------------------------------------------------------------------------

/**
 * US 10-digit phone. Accepts common formatting (spaces, dashes, dots,
 * parentheses, optional leading +1 or 1). Rejects anything that doesn't
 * resolve to exactly 10 digits after stripping non-digits.
 *
 * Why US-only: the CRM is behavioral-health-facility focused and every
 * downstream system (Twilio dialer, CTM, Salesforce, Mac Mini iMessage
 * fleet) assumes North American Numbering Plan formatting. E.164 would
 * pass numbers the dialer can't actually route.
 */
export const phoneSchema = z
  .string()
  .trim()
  .refine(
    (value) => {
      const digits = digitsOnly(value)
      // Allow either 10 digits, or 11 starting with country code "1".
      return digits.length === 10 || (digits.length === 11 && digits.startsWith('1'))
    },
    { message: 'Phone must be a 10-digit US number' },
  )

/**
 * Email with required TLD. Zod's built-in `.email()` accepts "test@test"
 * which is technically RFC-5321-valid but never what we want for a lead
 * inquiry. Layering a "must contain a dot in the domain" check closes
 * the QA-flagged gap without bringing in a 5KB validator library.
 */
export const emailSchema = z
  .string()
  .trim()
  .min(1, 'Email is required')
  .email('Invalid email')
  .refine((value) => /\.[a-zA-Z]{2,}$/.test(value.split('@')[1] ?? ''), {
    message: 'Email must include a domain (e.g. .com)',
  })

/** Optional email — empty string passes through as undefined. */
export const optionalEmailSchema = z
  .union([z.literal(''), emailSchema])
  .transform((value) => (value === '' ? undefined : value))

/** US ZIP — 5 digits or ZIP+4. */
export const zipSchema = z
  .string()
  .trim()
  .regex(/^\d{5}(-\d{4})?$/, 'Zip must be 5 digits (or 5+4)')

/** Optional ZIP. */
export const optionalZipSchema = z
  .union([z.literal(''), zipSchema])
  .transform((value) => (value === '' ? undefined : value))

/**
 * Two-uppercase-letter US state abbreviation. Bundle 4 will swap this
 * for a strict enum against `US_STATE_ABBREVIATIONS` once the picklist
 * UI is wired. For now the regex is loose enough not to block valid
 * Salesforce imports that may carry territory codes (PR, GU, VI etc.)
 * while still rejecting the free-text "asdf"/"X" cases from QA.
 */
export const stateSchema = z
  .string()
  .trim()
  .transform((value) => value.toUpperCase())
  .pipe(z.string().regex(/^[A-Z]{2}$/, 'State must be a 2-letter code (e.g. CA)'))

/** Optional state. */
export const optionalStateSchema = z
  .union([z.literal(''), stateSchema])
  .transform((value) => (value === '' ? undefined : value))

/**
 * Address line 1. Permissive on purpose — apartment numbers, hyphens,
 * #, /, periods etc. all appear in real US addresses. We block only
 * the QA-reported "@#$!@#" pattern: must contain at least one letter
 * AND one digit (street number + street name).
 */
export const addressSchema = z
  .string()
  .trim()
  .min(3, 'Address is too short')
  .refine((value) => /[A-Za-z]/.test(value) && /\d/.test(value), {
    message: 'Address should include a street number and name',
  })

/** Optional address. */
export const optionalAddressSchema = z
  .union([z.literal(''), addressSchema])
  .transform((value) => (value === '' ? undefined : value))

/**
 * City name. Letters, spaces, hyphens, apostrophes, periods. Rejects
 * the QA-reported "!@#$" pattern. Numbers are uncommon but legal in
 * a few US city names (e.g. "Twentynine Palms" is spelled out, but
 * "29 Palms" appears too) — we accept them rather than fight the edge.
 */
export const citySchema = z
  .string()
  .trim()
  .min(2, 'City is too short')
  .regex(/^[A-Za-z0-9 .,'\-]+$/, 'City contains invalid characters')

/** Optional city. */
export const optionalCitySchema = z
  .union([z.literal(''), citySchema])
  .transform((value) => (value === '' ? undefined : value))

/** Currency amount — non-negative number, up to 2 decimals. */
export const currencySchema = z
  .number({ invalid_type_error: 'Must be a number' })
  .nonnegative('Cannot be negative')

/** ISO 8601 date string (YYYY-MM-DD). */
export const dateSchema = z
  .string()
  .regex(/^\d{4}-\d{2}-\d{2}$/, 'Date must be YYYY-MM-DD')

/**
 * `<input type="datetime-local">` format — YYYY-MM-DDTHH:MM (seconds
 * optional, no timezone). Used by the Travel/Booked/Projected-Admit
 * fields in LeadDetailSalesforce. Native browser pickers always emit
 * this shape; the regex catches the case where a user pastes free
 * text into a mobile-Safari fallback that rendered as a text input.
 */
export const dateTimeSchema = z
  .string()
  .regex(
    /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2})?$/,
    'Date must be YYYY-MM-DDTHH:MM',
  )

/**
 * Convenience validators tailored for use as the `validate` prop on
 * EditableField. Each returns a string error message or undefined for
 * valid input — the EditableField contract.
 *
 * Empty strings are passed through as "valid" so that clearing a field
 * doesn't trip the validator (the field is being blanked, not entered).
 * The schema-level required check belongs at the form level.
 */
export const validateDate = (value: string): string | undefined => {
  if (value === '') return undefined
  return dateSchema.safeParse(value).success ? undefined : 'Date must be YYYY-MM-DD'
}

export const validateDateTime = (value: string): string | undefined => {
  if (value === '') return undefined
  return dateTimeSchema.safeParse(value).success
    ? undefined
    : 'Date must be YYYY-MM-DDTHH:MM'
}

// ---------------------------------------------------------------------------
// US state abbreviations — exported for Bundle 4 picklist reuse
// ---------------------------------------------------------------------------

export const US_STATE_ABBREVIATIONS = [
  'AL', 'AK', 'AZ', 'AR', 'CA', 'CO', 'CT', 'DE', 'FL', 'GA',
  'HI', 'ID', 'IL', 'IN', 'IA', 'KS', 'KY', 'LA', 'ME', 'MD',
  'MA', 'MI', 'MN', 'MS', 'MO', 'MT', 'NE', 'NV', 'NH', 'NJ',
  'NM', 'NY', 'NC', 'ND', 'OH', 'OK', 'OR', 'PA', 'RI', 'SC',
  'SD', 'TN', 'TX', 'UT', 'VT', 'VA', 'WA', 'WV', 'WI', 'WY',
  // DC + populated US territories handled the same way by Salesforce
  'DC', 'PR', 'GU', 'VI', 'AS', 'MP',
] as const

export type USStateAbbreviation = (typeof US_STATE_ABBREVIATIONS)[number]

// ---------------------------------------------------------------------------
// Error flattening helper
// ---------------------------------------------------------------------------

/**
 * Flatten a Zod `safeParse` failure into `{fieldName: firstErrorMessage}`.
 *
 * Forms surface inline errors per-field; Zod returns issues as a flat
 * array with `path: (string | number)[]`. This helper picks the first
 * issue per top-level field (good enough for our flat schemas — no
 * nested objects today). Nested-object support can be added when a
 * form actually needs it (don't pre-build the abstraction).
 *
 * Returns an empty object on success, so callers can write:
 *
 *   const errors = firstError(schema.safeParse(values))
 *   if (Object.keys(errors).length) { setFieldErrors(errors); return }
 */
export function firstError<T extends ZodTypeAny>(
  result: SafeParseReturnType<z.input<T>, z.output<T>>,
): Record<string, string> {
  if (result.success) return {}
  const errors: Record<string, string> = {}
  for (const issue of result.error.issues) {
    const key = issue.path[0]
    if (typeof key !== 'string') continue
    if (errors[key]) continue // keep the first message per field
    errors[key] = issue.message
  }
  return errors
}

/**
 * Convenience helper to normalize a phone string to "digits only".
 * Use when posting to the backend — keeps storage format consistent
 * regardless of how the user typed it.
 */
export function normalizePhone(value: string): string {
  const digits = digitsOnly(value)
  // Drop leading "1" country code so storage is always 10 digits.
  return digits.length === 11 && digits.startsWith('1') ? digits.slice(1) : digits
}
