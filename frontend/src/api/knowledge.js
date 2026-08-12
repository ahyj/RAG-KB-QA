import api from './index'

export const knowledgeApi = {
  upload: (file) => {
    const formData = new FormData()
    formData.append('file', file)
    return api.post('/knowledge/upload', formData)
  },
  list: (page = 1, pageSize = 20) =>
    api.get('/knowledge/list', { params: { page, page_size: pageSize } }),
  getContent: (id) => api.get(`/knowledge/${id}/content`),
  getFileUrl: async (id) => {
    const res = await api.get(`/knowledge/${id}/file`, { responseType: 'blob' })
    return URL.createObjectURL(res.data)
  },
  delete: (id) => api.delete(`/knowledge/${id}`),
}
