import api from './index'

export const knowledgeApi = {
  upload: (file) => {
    const formData = new FormData()
    formData.append('file', file)
    return api.post('/knowledge/upload', formData)
  },
  list: (page = 1, pageSize = 20) =>
    api.get('/knowledge/list', { params: { page, page_size: pageSize } }),
  delete: (id) => api.delete(`/knowledge/${id}`),
}
