import api from './index'

export const conversationsApi = {
  create: (title) =>
    api.post('/conversations', { title: title || '新对话' }),
  list: (page = 1, pageSize = 20) =>
    api.get('/conversations', { params: { page, page_size: pageSize } }),
  detail: (id) => api.get(`/conversations/${id}`),
  rename: (id, title) =>
    api.put(`/conversations/${id}`, { title }),
  delete: (id) => api.delete(`/conversations/${id}`),
  ask: (id, question) =>
    api.post(`/conversations/${id}/ask`, { question }),
  stream: (id, question, signal) =>
    fetch(`/api/conversations/${id}/stream`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${localStorage.getItem('access_token')}`,
      },
      body: JSON.stringify({ question }),
      signal,
    }),
}
