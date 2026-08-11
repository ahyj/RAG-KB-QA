import { defineStore } from 'pinia'
import { ref } from 'vue'
import { authApi } from '../api/auth'

export const useUserStore = defineStore('user', () => {
  const user = ref(null)
  const token = ref(localStorage.getItem('access_token') || '')

  async function login(username, password) {
    const res = await authApi.login(username, password)
    token.value = res.data.access_token
    localStorage.setItem('access_token', token.value)
    await fetchUser()
    return res.data
  }

  async function register(username, password) {
    const res = await authApi.register(username, password)
    return res.data
  }

  async function fetchUser() {
    try {
      const res = await authApi.getMe()
      user.value = res.data
    } catch {
      user.value = null
    }
  }

  function logout() {
    token.value = ''
    user.value = null
    localStorage.removeItem('access_token')
  }

  return { user, token, login, register, fetchUser, logout }
})
