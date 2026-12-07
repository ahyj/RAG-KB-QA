<template>
  <div class="conversation-detail">
    <div class="chat-col">
      <header class="conv-header">
        <h1>{{ convTitle }}</h1>
        <span class="chip">检索范围：全部文档</span>
      </header>

      <!-- 消息列表；点击回答中的 [N] 角标定位右侧原文 -->
      <div class="messages-area" ref="messagesArea" @click="onCiteClick">
        <div v-if="messages.length === 0 && !generating" class="empty-state">
          <el-icon :size="48"><ChatDotRound /></el-icon>
          <p>输入问题开始提问，可以连续追问</p>
        </div>
        <div v-for="(msg, i) in messages" :key="msg.id" class="msg" :class="msg.role">
          <div v-if="msg.role !== 'user'" class="bot">AI</div>
          <div>
            <div class="bubble" v-html="msg.role === 'user' ? escapeHtml(msg.content) : renderAnswer(msg.content, i)"></div>
            <div v-if="msg.role !== 'user'" class="meta">
              <span>📎 {{ msg.citations?.length || 0 }} 条引用</span>
            </div>
          </div>
        </div>

        <!-- 正在生成 -->
        <div v-if="generating" class="msg assistant">
          <div class="bot">AI</div>
          <div class="bubble" v-html="renderMarkdown(streamingAnswer || '思考中...')"></div>
        </div>
      </div>

      <!-- 输入区 -->
      <div class="inputbar">
        <div class="box">
          <el-input
            v-model="question"
            type="textarea"
            :autosize="{ minRows: 2, maxRows: 6 }"
            resize="none"
            placeholder="输入问题，可基于上文继续追问"
            :disabled="generating"
            @keydown.enter.exact.prevent="handleSend"
          />
          <div class="row">
            <span class="hint">Enter 发送 · Shift+Enter 换行</span>
            <el-button type="primary" @click="handleSend" :loading="generating" :disabled="!question.trim()">发送</el-button>
          </div>
        </div>
      </div>
    </div>

    <!-- 右侧引用原文栏：显示当前选中回答的引用 -->
    <section class="panel">
      <h2>📖 引用原文</h2>
      <p class="sub">点击回答中的角标定位到对应原文，便于逐条核对</p>
      <div class="cites">
        <div v-if="panelCitations.length === 0" class="sub">暂无引用</div>
        <div
          v-for="c in panelCitations"
          :key="c.index"
          :id="`cite-${c.index}`"
          class="cite"
          :class="{ act: activeCite === c.index }"
        >
          <div class="fn">[{{ c.index }}] {{ c.filename }}</div>
          <blockquote>{{ c.content_summary }}</blockquote>
        </div>
      </div>
    </section>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, nextTick, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import MarkdownIt from 'markdown-it'
import { conversationsApi } from '../api/conversations'

const route = useRoute()
const router = useRouter()
const md = new MarkdownIt({ breaks: true })

const convTitle = ref('加载中...')
const messages = ref([])
const question = ref('')
const generating = ref(false)
const streamingAnswer = ref('')
const messagesArea = ref(null)

onMounted(() => {
  if (route.params.id) loadConversation()
  else resetToNewConversation()
})

// 侧边栏切换对话时组件复用，需要重新加载；地址里没有 id 时回到空白新对话页
let skipNextLoad = false
watch(() => route.params.id, (id) => {
  // 首次提问创建对话后的跳转是本次提问引起的，跳过重载以免打断正在显示的回答
  if (skipNextLoad) {
    skipNextLoad = false
    return
  }
  if (id) loadConversation()
  else resetToNewConversation()
})

// 地址里没有对话 id 时，只展示空白聊天页，不调用接口，避免产生空对话
function resetToNewConversation() {
  convTitle.value = '新对话'
  messages.value = []
  selectedMsg.value = null
  activeCite.value = null
  streamingAnswer.value = ''
}

// 右侧面板展示的回答：默认最新一条 AI 回答，点击角标后切换到该回答
const selectedMsg = ref(null)
const activeCite = ref(null)
const panelCitations = computed(() => {
  const list = messages.value
  const msg = selectedMsg.value != null ? list[selectedMsg.value] : [...list].reverse().find(m => m.role !== 'user')
  return msg?.citations || []
})

function escapeHtml(t) {
  return t.replace(/[&<>"']/g, ch => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch]))
}

// 把回答里的 [N] 渲染成可点击角标，data-m 记录所属消息下标
function renderAnswer(content, msgIndex) {
  return renderMarkdown(content).replace(/\[(\d+)\]/g, `<sup class="cite-mark" data-m="${msgIndex}" data-c="$1">$1</sup>`)
}

async function onCiteClick(e) {
  const el = e.target.closest('.cite-mark')
  if (!el) return
  selectedMsg.value = Number(el.dataset.m)
  activeCite.value = Number(el.dataset.c)
  await nextTick()
  document.getElementById(`cite-${activeCite.value}`)?.scrollIntoView({ behavior: 'smooth', block: 'center' })
}

async function loadConversation() {
  try {
    const res = await conversationsApi.detail(route.params.id)
    convTitle.value = res.data.title
    selectedMsg.value = null
    activeCite.value = null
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

  let convId = route.params.id

  try {
    // 地址里没有对话 id 时，先创建对话并替换地址，再用新 id 提问
    if (!convId) {
      const created = await conversationsApi.create('新对话')
      convId = created.data.id
      convTitle.value = created.data.title
      skipNextLoad = true
      await router.replace(`/conversations/${convId}`)
    }

    // 添加用户消息到列表
    messages.value.push({
      id: Date.now(),
      role: 'user',
      content: q,
      citations: null,
    })
    await nextTick()
    scrollToBottom()

    const controller = new AbortController()
    const response = await conversationsApi.stream(convId, q, controller.signal)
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
      // 最后一段可能是没收完的半行，留在缓冲区等下一段拼起来再处理
      buffer = lines.pop()
      for (const line of lines) {
        if (!line.startsWith('data: ')) continue
        const payload = line.slice(6)
        if (payload === '[DONE]') continue
        // 后端约定文字和引用都用 JSON 编码：字符串是回答片段，带 filename 的数组是引用
        let parsed
        try {
          parsed = JSON.parse(payload)
        } catch {
          continue
        }
        if (typeof parsed === 'string') {
          fullAnswer += parsed
          streamingAnswer.value = fullAnswer
        } else if (Array.isArray(parsed) && parsed.length > 0 && parsed[0].filename) {
          citations = parsed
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
    if (e.name !== 'AbortError' && convId) {
      // 降级为非流式
      try {
        const res = await conversationsApi.ask(convId, q)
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
.conversation-detail { display: flex; height: 100vh; }
.chat-col { flex: 1; min-width: 0; display: flex; flex-direction: column; }
.conv-header {
  height: 56px; flex: none; background: #fff; border-bottom: 1px solid #e5e7eb;
  display: flex; align-items: center; padding: 0 24px; gap: 12px;
}
.conv-header h1 { font-size: 15px; font-weight: 600; margin: 0; }
.chip { font-size: 12px; background: #eaf1fb; color: #1e4fa8; padding: 3px 8px; border-radius: 99px; }
.messages-area { flex: 1; overflow: auto; padding: 28px 0; }
.msg { max-width: 760px; margin: 0 auto 22px; padding: 0 24px; display: flex; gap: 12px; }
.msg.user { justify-content: flex-end; }
.bubble {
  padding: 12px 16px; border-radius: 6px; background: #fff; line-height: 1.75;
  box-shadow: 0 1px 2px rgba(0, 0, 0, .06); max-width: 640px; white-space: normal; word-break: break-word;
}
.msg.user .bubble { background: #1e4fa8; color: #fff; white-space: pre-wrap; }
.bubble :deep(p) { margin: 0 0 6px; }
.bubble :deep(p:last-child) { margin-bottom: 0; }
.bubble :deep(.cite-mark) {
  background: #eaf1fb; color: #1e4fa8; border-radius: 4px; padding: 0 5px;
  font-size: 11px; cursor: pointer; margin: 0 2px;
}
.bot {
  width: 30px; height: 30px; border-radius: 6px; background: #eaf1fb; color: #1e4fa8;
  display: grid; place-items: center; flex: none; font-weight: 700; font-size: 13px;
}
.meta { font-size: 12px; color: #9ca3af; margin-top: 8px; }
.empty-state { text-align: center; padding: 80px 0; color: #9ca3af; }
.inputbar { padding: 12px 24px 22px; }
.box {
  max-width: 760px; margin: 0 auto; background: #fff; border: 1px solid #e5e7eb;
  border-radius: 6px; padding: 12px; box-shadow: 0 4px 16px rgba(0, 0, 0, .05);
}
.box :deep(.el-textarea__inner) { box-shadow: none; padding: 0; }
.row { display: flex; justify-content: space-between; align-items: center; margin-top: 8px; }
.hint { font-size: 12px; color: #9ca3af; }
.panel {
  width: 340px; flex: none; background: #fff; border-left: 1px solid #e5e7eb;
  display: flex; flex-direction: column;
}
.panel h2 { font-size: 14px; padding: 18px 18px 4px; margin: 0; }
.sub { font-size: 12px; color: #9ca3af; padding: 0 18px 12px; margin: 0; }
.cites { overflow: auto; padding: 0 14px 14px; }
.cite { border: 1px solid #e5e7eb; border-radius: 6px; padding: 12px; margin-bottom: 10px; transition: .2s; }
.cite.act { border-color: #1e4fa8; box-shadow: 0 0 0 3px #eaf1fb; }
.fn { font-size: 12px; font-weight: 600; color: #374151; margin-bottom: 6px; }
blockquote {
  margin: 0; font-size: 13px; color: #4b5563; line-height: 1.65;
  border-left: 3px solid #b9cde9; padding-left: 8px;
}
</style>
