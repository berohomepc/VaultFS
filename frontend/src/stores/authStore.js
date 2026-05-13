import { create } from 'zustand'
import { persist } from 'zustand/middleware'

export const useAuthStore = create(
  persist(
    (set) => ({
      accessToken: null,
      refreshToken: null,
      username: null,
      userId: null,
      isAdmin: false,
      _hydrated: false,

      setHydrated: () => set({ _hydrated: true }),
      setTokens: (accessToken, refreshToken) => set({ accessToken, refreshToken }),
      login: (accessToken, refreshToken, username, userId, isAdmin = false) =>
        set({ accessToken, refreshToken, username, userId, isAdmin }),
      logout: () =>
        set({ accessToken: null, refreshToken: null, username: null, userId: null, isAdmin: false }),
    }),
    {
      name: 'vaultfs-auth',
      partialize: (s) => ({
        accessToken: s.accessToken,
        refreshToken: s.refreshToken,
        username: s.username,
        userId: s.userId,
        isAdmin: s.isAdmin,
      }),
      onRehydrateStorage: () => (state) => state?.setHydrated(),
    },
  ),
)
