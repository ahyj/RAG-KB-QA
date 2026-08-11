import api from './index'

export const qaApi = {
  ask: (question) =>
    api.post('/qa/ask', { question }),
  // 流式问答：返回 fetch response，由调用方处理 SSE
  stream: (question, signal) =>
    fetch('/api/qa/stream', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${localStorage.getItem('access_token')}`,
      },
      body: JSON.stringify({ question }),
      signal,
    }),
}
