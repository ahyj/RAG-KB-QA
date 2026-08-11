<template>
  <div class="conversation-detail">
    <!-- 顶部信息 -->
    <div class="conv-header">
      <el-button text @click="$router.push('/conversations')">
        <el-icon><ArrowLeft /></el-icon> 返回列表
      </el-button>
      <span class="conv-title">{{ convTitle }}</span>
    </div>

    <!-- 消息列表 -->
    <div class="messages-area" ref="messagesArea">
      <div v-if="messages.length === 0" class="empty-state">
        <p>开始对话吧</p>
      </div>
      <div v-for="msg in messages" :key="msg.id" class="message" :class="msg.role">
        <div class="message-avatar">
          <el-icon :size="28" v-if="msg.role === 'user'"><UserFilled /></el-icon>
          <el-icon :size="28" v-else><Cpu /></el-icon>
        </div>
        <div class="message-body">
          <div class="message-role">{{ msg.role === 'user' ? '我' : 'AI 助手' }}</div>
          <div class="message-content" v-html="renderMarkdown(msg.content)"></div>
          <div v-if="msg.citations && msg.citations.length > 0" class="msg-citations">
            <span style="color: #909399; font-size: 12px;">📖 参考：</span>
            <el-tag v-for="c in msg.citations" :key="c.index" size="small" type="info" style="margin: 2px;">
              [{{ c.index }}] {{ c.filename }}
            </el-tag>
          </div>
        </div>
      </div>

      <!-- 正在输入 -->
      <div v-if="generating" class="message assistant">
        <div class="message-avatar">
          <el-icon :size="28"><Cpu /></el-icon>
        </div>
        <div class="message-body">
          <div class="message-role">AI 助手</div>
          <div class="message-content" v-html="renderMarkdown(streamingAnswer || '思考中...')"></div>
        </div>
      </div>
    </div>

    <!-- 输入区 -->
    <div class="input-area">
      <el-input
        v-model="question"
        placeholder="输入您的问题..."
        @keydown.enter.ctrl="handleSend"
        :disabled="generating"
      >
        <template #append>
          <el-button type="primary" @click="handleSend" :loading="generating" :disabled="!question.trim()">
            发送
          </el-button>
        </template>
      </el-input>
    </div>
  </div>
</template>

<script setup>
import { ref, onMounted, nextTick } from 'vue'
import { useRoute } from 'vue-router'
import MarkdownIt from 'markdown-it'
import { conversationsApi } from '../api/conversations'

const route = useRoute()
const md = new MarkdownIt({ breaks: true })

const convTitle = ref('加载中...')
const messages = ref([])
const question = ref('')
const generating = ref(false)
const streamingAnswer = ref('')
const messagesArea = ref(null)

onMounted(async () => {
  await loadConversation()
})

async function loadConversation() {
  try {
    const res = await conversationsApi.detail(route.params.id)
    convTitle.value = res.data.title
    messages.value = res.data.messages || []
    await nextTick()
    scrollToBottom()
  } catch { /* handled */ }
}

function renderMarkdown(content) {
  if (!content) return ''
  return md.render(content)
}

async function handleSend() {
  const q = question.value.trim()
  if (!q || generating.value) return
  question.value = ''
  generating.value = true
  streamingAnswer.value = ''

  // 添加用户消息到列表
  messages.value.push({
    id: Date.now(),
    role: 'user',
    content: q,
    citations: null,
  })
  await nextTick()
  scrollToBottom()

  try {
    const controller = new AbortController()
    const response = await conversationsApi.stream(route.params.id, q, controller.signal)
    const reader = response.body.getReader()
    const decoder = new TextDecoder()
    let buffer = ''
    let citations = []
    let fullAnswer = ''

    while (true) {
      const { done, value } = await reader.read()
      if (done) break
      buffer += decoder.decode(value, { stream: true })
      const lines = buffer.split('\n')
      buffer = ''
      for (const line of lines) {
        if (line.startsWith('data: ')) {
          const content = line.slice(6)
          if (content === '[DONE]') continue
          // 先尝试 JSON 解析（引用数据），失败则当文本处理
          try {
            const parsed = JSON.parse(content)
            if (Array.isArray(parsed) && parsed.length > 0 && parsed[0].filename) {
              citations = parsed
            }
          } catch {
            fullAnswer += content
            streamingAnswer.value = fullAnswer
          }
        }
      }
      await nextTick()
      scrollToBottom()
    }

    // 添加 AI 消息到本地列表（不重新拉取，避免覆盖和丢失）
    messages.value.push({
      id: Date.now() + 1,
      role: 'assistant',
      content: fullAnswer,
      citations,
    })
    streamingAnswer.value = ''
  } catch (e) {
    if (e.name !== 'AbortError') {
      // 降级为非流式
      try {
        const res = await conversationsApi.ask(route.params.id, q)
        messages.value.push({
          id: Date.now() + 1,
          role: 'assistant',
          content: res.data.answer,
          citations: res.data.citations,
        })
      } catch { /* handled */ }
    }
  } finally {
    generating.value = false
    streamingAnswer.value = ''
  }
}

function scrollToBottom() {
  const el = messagesArea.value
  if (!el) return
  // 仅当用户在底部附近时才自动滚动（允许 100px 的缓冲区）
  const isNearBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 100
  if (isNearBottom) {
    el.scrollTop = el.scrollHeight
  }
}
</script>

<style scoped>
.conversation-detail {
  display: flex;
  flex-direction: column;
  height: calc(100vh - 100px);
}
.conv-header {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 8px 16px;
  background: #fff;
  border-radius: 8px;
  margin-bottom: 12px;
}
.conv-title { font-size: 16px; font-weight: bold; }
.messages-area {
  flex: 1;
  overflow-y: auto;
  padding: 12px 0;
}
.message {
  display: flex;
  gap: 12px;
  margin-bottom: 16px;
  padding: 0 16px;
}
.message.user { flex-direction: row-reverse; }
.message-avatar {
  width: 40px;
  height: 40px;
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  background: #e8f4ff;
  flex-shrink: 0;
}
.message.user .message-avatar { background: #e8f5e9; }
.message-body {
  max-width: 75%;
  background: #fff;
  padding: 12px 16px;
  border-radius: 12px;
  box-shadow: 0 1px 2px rgba(0,0,0,0.06);
}
.message-role { font-size: 12px; color: #909399; margin-bottom: 4px; }
.message-content { line-height: 1.7; }
.msg-citations { margin-top: 8px; display: flex; flex-wrap: wrap; gap: 4px; align-items: center; }
.input-area {
  padding: 12px 0;
  background: #f0f2f5;
}
.empty-state { text-align: center; padding: 60px 0; color: #c0c4cc; }
</style>
