<template>
  <div class="qa-page">
    <el-card>
      <template #header>
        <span style="font-size: 16px; font-weight: bold;">智能问答</span>
      </template>

      <!-- 问题输入区 -->
      <div class="input-area">
        <el-input
          v-model="question"
          type="textarea"
          :rows="3"
          placeholder="请输入您的问题，例如：入职3年的员工有多少天年假？"
          @keydown.enter.ctrl="handleAsk"
        />
        <div style="margin-top: 12px; display: flex; gap: 10px;">
          <el-button type="primary" @click="handleAsk" :loading="asking">
            <el-icon><Promotion /></el-icon> 发送
          </el-button>
          <el-button @click="question = ''; answer = ''; citations = []; searchResults = []; fromCache = false;">
            清空
          </el-button>
          <span v-if="fromCache" style="color: #67c23a; line-height: 32px; margin-left: 8px;">
            ⚡ 来自缓存（秒级响应）
          </span>
        </div>
      </div>

      <!-- 回答区域 -->
      <div v-if="answer" class="answer-area">
        <el-divider />
        <div class="answer-content">
          <div v-html="renderedAnswer" class="markdown-body"></div>
        </div>

        <!-- 引用来源 -->
        <div v-if="citations.length > 0" class="citations-area">
          <h4>📖 参考来源</h4>
          <div v-for="c in citations" :key="c.index" class="citation-item">
            <el-tag size="small" type="info">[{{ c.index }}]</el-tag>
            <span class="citation-file">{{ c.filename }}</span>
            <span class="citation-summary">{{ c.content_summary }}</span>
          </div>
        </div>

        <!-- 检索结果 -->
        <div v-if="searchResults.length > 0" style="margin-top: 16px;">
          <el-collapse>
            <el-collapse-item title="🔍 检索详情（{{ searchResults.length }} 条相关片段）">
              <div v-for="r in searchResults" :key="r.chunk_id" class="search-item">
                <div class="search-meta">
                  <el-tag size="small">{{ r.filename }}</el-tag>
                  <span style="color: #909399; font-size: 12px;">相似度: {{ (r.score * 100).toFixed(1) }}%</span>
                </div>
                <p class="search-content">{{ r.content.substring(0, 200) }}...</p>
              </div>
            </el-collapse-item>
          </el-collapse>
        </div>
      </div>

      <!-- 空状态 -->
      <div v-else class="empty-state">
        <el-icon :size="64" color="#c0c4cc"><ChatDotRound /></el-icon>
        <p>输入问题开始智能问答</p>
      </div>
    </el-card>
  </div>
</template>

<script setup>
import { ref } from 'vue'
import { ElMessage } from 'element-plus'
import MarkdownIt from 'markdown-it'
import { qaApi } from '../api/qa'

const md = new MarkdownIt({ breaks: true })

const question = ref('')
const answer = ref('')
const citations = ref([])
const searchResults = ref([])
const fromCache = ref(false)
const asking = ref(false)

const renderedAnswer = ref('')

async function handleAsk() {
  const q = question.value.trim()
  if (!q) {
    ElMessage.warning('请输入问题')
    return
  }
  asking.value = true
  answer.value = ''
  citations.value = []
  searchResults.value = []
  fromCache.value = false
  renderedAnswer.value = ''

  try {
    // 使用流式接口获得实时输出
    const controller = new AbortController()
    const response = await qaApi.stream(q, controller.signal)
    const reader = response.body.getReader()
    const decoder = new TextDecoder()
    let buffer = ''
    let currentEvent = ''

    while (true) {
      const { done, value } = await reader.read()
      if (done) break
      buffer += decoder.decode(value, { stream: true })

      // 处理 SSE 事件（event: 与 data: 配对处理）
      const lines = buffer.split('\n')
      buffer = ''
      for (const line of lines) {
        if (line.startsWith('event: ')) {
          currentEvent = line.slice(7).trim()
        } else if (line.startsWith('data: ')) {
          const content = line.slice(6)
          if (content === '[DONE]') {
            // 流结束
            continue
          }
          // 尝试解析 JSON（引用数据），失败则当文本处理
          try {
            const parsed = JSON.parse(content)
            if (Array.isArray(parsed) && parsed.length > 0 && parsed[0].filename) {
              citations.value = parsed
            }
          } catch {
            // 纯文本：追加到回答
            answer.value += content
            renderedAnswer.value = md.render(answer.value)
          }
        }
      }
    }
    renderedAnswer.value = md.render(answer.value)
  } catch (e) {
    if (e.name !== 'AbortError') {
      // 流式失败时降级使用非流式
      try {
        const res = await qaApi.ask(q)
        answer.value = res.data.answer
        citations.value = res.data.citations
        searchResults.value = res.data.search_results
        fromCache.value = res.data.from_cache || false
        renderedAnswer.value = md.render(answer.value)
      } catch { /* 错误由拦截器处理 */ }
    }
  } finally {
    asking.value = false
  }
}
</script>

<style scoped>
.qa-page { max-width: 900px; margin: 0 auto; }
.input-area { margin-bottom: 16px; }
.answer-area { margin-top: 16px; }
.answer-content {
  background: #fafafa;
  padding: 20px;
  border-radius: 8px;
  line-height: 1.8;
}
.citations-area {
  margin-top: 20px;
  padding: 16px;
  background: #f0f9ff;
  border-radius: 8px;
}
.citation-item {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  padding: 6px 0;
  border-bottom: 1px solid #e4e7ed;
}
.citation-item:last-child { border-bottom: none; }
.citation-file { font-weight: bold; color: #409EFF; min-width: 120px; }
.citation-summary { color: #606266; font-size: 13px; }
.search-item { padding: 10px 0; border-bottom: 1px solid #ebeef5; }
.search-meta { display: flex; gap: 10px; align-items: center; margin-bottom: 4px; }
.search-content { color: #606266; font-size: 13px; margin: 0; }
.empty-state { text-align: center; padding: 60px 0; color: #c0c4cc; }
.empty-state p { margin-top: 16px; font-size: 14px; }
</style>
