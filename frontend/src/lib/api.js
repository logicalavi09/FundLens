import axios from 'axios'

let accessToken = null

export function setAccessToken(token) {
  accessToken = token || null
}

export const api = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL || '',
  timeout: 45000,
  headers: { Accept: 'application/json' },
})

api.interceptors.request.use((config) => {
  if (accessToken) {
    config.headers = config.headers || {}
    config.headers.Authorization = `Bearer ${accessToken}`
  }
  return config
})

export function toApiError(error) {
  if (axios.isAxiosError(error)) {
    const status = error.response?.status ?? 0
    const payload = error.response?.data?.error
    if (payload && typeof payload === 'object') {
      return {
        status,
        code: payload.code || 'api_error',
        message: payload.message || 'Something went wrong.',
        details: payload.details || null,
        retryAfter: error.response?.headers?.['retry-after'] || null,
      }
    }
    if (error.code === 'ECONNABORTED') {
      return { status, code: 'timeout', message: 'The request took too long. Please try again.', details: null }
    }
    if (!error.response) {
      return {
        status,
        code: 'network_error',
        message: 'Could not reach the FundLens API. Check that the backend is running and try again.',
        details: null,
      }
    }
    return { status, code: 'http_error', message: `Request failed (HTTP ${status}).`, details: null }
  }
  return { status: 0, code: 'unknown_error', message: error?.message || 'Unexpected error.', details: null }
}

export function errorMessage(error) {
  if (!error) return ''
  if (typeof error === 'string') return error
  return error.message || 'Something went wrong.'
}

export const apiPaths = {
  health: '/api/health',
  fundFilters: '/api/funds/filters',
  funds: '/api/funds',
  fund: (id) => `/api/funds/${id}`,
  fundNav: (id) => `/api/funds/${id}/nav`,
  fundMetrics: (id) => `/api/funds/${id}/metrics`,
  compare: '/api/compare',
  comparisons: '/api/comparisons',
  comparison: (id) => `/api/comparisons/${id}`,
  aiStatus: '/api/ai/status',
  aiExplain: '/api/ai/explain',
  aiChat: '/api/ai/chat',
  conversations: '/api/ai/chat/conversations',
  conversation: (id) => `/api/ai/chat/conversations/${id}`,
  me: '/api/auth/me',
}
