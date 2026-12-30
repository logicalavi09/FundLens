import { describe, expect, it } from 'vitest'
import { toApiError } from '../lib/api'

describe('toApiError', () => {
  it('extracts structured backend errors and Retry-After', () => {
    const error = {
      isAxiosError: true,
      response: {
        status: 429,
        headers: { 'retry-after': '30' },
        data: { error: { code: 'ai_rate_limited', message: 'Slow down.', details: { limit: 10 } } },
      },
    }
    expect(toApiError(error)).toEqual({
      status: 429,
      code: 'ai_rate_limited',
      message: 'Slow down.',
      details: { limit: 10 },
      retryAfter: '30',
    })
  })

  it('reports network failures in plain language', () => {
    const result = toApiError({ isAxiosError: true, response: undefined, code: 'ERR_NETWORK' })
    expect(result.code).toBe('network_error')
    expect(result.message).toMatch(/Could not reach the FundLens API/)
  })

  it('falls back for non-axios errors', () => {
    expect(toApiError(new Error('boom')).message).toBe('boom')
    expect(toApiError(null).code).toBe('unknown_error')
  })
})
