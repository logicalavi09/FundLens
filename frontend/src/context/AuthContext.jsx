import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import { isSupabaseConfigured, supabase } from '../lib/supabase'
import { setAccessToken } from '../lib/api'

const AuthContext = createContext(null)
const DEV_TOKEN = import.meta.env.VITE_DEV_ACCESS_TOKEN || ''

function normalizeUser(session) {
  if (!session?.user) return null
  const metadata = session.user.user_metadata || {}
  return {
    id: session.user.id,
    email: session.user.email || null,
    displayName: metadata.display_name || metadata.full_name || metadata.name || null,
  }
}

export function AuthProvider({ children }) {
  const [session, setSession] = useState(null)
  const [loading, setLoading] = useState(true)

  const applySession = useCallback((nextSession) => {
    setAccessToken(nextSession?.access_token ?? null)
    setSession(nextSession ?? null)
  }, [])

  useEffect(() => {
    let active = true
    if (!isSupabaseConfigured) {
      if (DEV_TOKEN) {
        applySession({
          access_token: DEV_TOKEN,
          user: { id: 'dev-user', email: 'dev@localhost', user_metadata: { display_name: 'Local dev' } },
          dev: true,
        })
      }
      setLoading(false)
      return undefined
    }

    supabase.auth
      .getSession()
      .then(({ data }) => {
        if (!active) return
        applySession(data.session)
        setLoading(false)
      })
      .catch(() => {
        if (!active) return
        applySession(null)
        setLoading(false)
      })

    const { data: listener } = supabase.auth.onAuthStateChange((_event, nextSession) => {
      applySession(nextSession)
    })

    return () => {
      active = false
      listener.subscription.unsubscribe()
    }
  }, [applySession])

  const signIn = useCallback(async (email, password) => {
    if (!supabase) {
      throw new Error('Sign-in needs Supabase. Set VITE_SUPABASE_URL and VITE_SUPABASE_ANON_KEY in frontend/.env.')
    }
    const { data, error } = await supabase.auth.signInWithPassword({ email, password })
    if (error) throw new Error(error.message)
    applySession(data.session)
    return data
  }, [applySession])

  const signUp = useCallback(async (email, password, displayName) => {
    if (!supabase) {
      throw new Error('Registration needs Supabase. Set VITE_SUPABASE_URL and VITE_SUPABASE_ANON_KEY in frontend/.env.')
    }
    const { data, error } = await supabase.auth.signUp({
      email,
      password,
      options: { data: displayName ? { display_name: displayName } : undefined },
    })
    if (error) throw new Error(error.message)
    if (data.session) applySession(data.session)
    return { needsEmailConfirmation: !data.session, user: data.user }
  }, [applySession])

  const signOut = useCallback(async () => {
    if (supabase) {
      await supabase.auth.signOut()
    }
    applySession(null)
  }, [applySession])

  const value = useMemo(
    () => ({
      session,
      user: normalizeUser(session),
      loading,
      isAuthenticated: Boolean(session?.access_token),
      isConfigured: isSupabaseConfigured,
      devMode: !isSupabaseConfigured && Boolean(DEV_TOKEN),
      signIn,
      signUp,
      signOut,
      getAccessToken: () => session?.access_token ?? null,
    }),
    [session, loading, signIn, signUp, signOut],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth() {
  const context = useContext(AuthContext)
  if (!context) throw new Error('useAuth must be used within AuthProvider')
  return context
}
