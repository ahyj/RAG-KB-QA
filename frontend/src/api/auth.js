import api from './index'

export const authApi = {
  login: (username, password) =>
    api.post('/auth/login', { username, password }),
  register: (username, password) =>
    api.post('/auth/register', { username, password }),
  getMe: () => api.get('/auth/me'),
  changePassword: (oldPassword, newPassword) =>
    api.put('/auth/change-password', { old_password: oldPassword, new_password: newPassword }),
}
