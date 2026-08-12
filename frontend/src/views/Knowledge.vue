<template>
  <div class="knowledge-page">
    <el-card>
      <template #header>
        <div class="card-header">
          <span>知识库文档管理</span>
          <el-upload
            :before-upload="handleUpload"
            :show-file-list="false"
            accept=".pdf,.docx,.txt,.md,.html"
          >
            <el-button type="primary">
              <el-icon><Upload /></el-icon> 上传文档
            </el-button>
          </el-upload>
        </div>
      </template>

      <!-- 文档列表 -->
      <el-table :data="documents" v-loading="loading" stripe>
        <el-table-column type="index" label="序号" width="70" />
        <el-table-column prop="filename" label="文件名" min-width="200" />
        <el-table-column prop="file_type" label="类型" width="80">
          <template #default="{ row }">
            <el-tag size="small">{{ row.file_type.toUpperCase() }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="file_size" label="大小" width="100">
          <template #default="{ row }">
            {{ formatSize(row.file_size) }}
          </template>
        </el-table-column>
        <el-table-column prop="chunk_count" label="分段数" width="80" />
        <el-table-column prop="status" label="状态" width="120">
          <template #default="{ row }">
            <el-tag :type="statusType(row.status)" size="small">
              {{ statusText(row.status) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="created_at" label="上传时间" width="180">
          <template #default="{ row }">
            {{ formatDate(row.created_at) }}
          </template>
        </el-table-column>
        <el-table-column label="操作" width="140" fixed="right">
          <template #default="{ row }">
            <el-button type="primary" size="small" text @click="handleView(row)">
              <el-icon><View /></el-icon>
            </el-button>
            <el-button type="danger" size="small" text @click="handleDelete(row)">
              <el-icon><Delete /></el-icon>
            </el-button>
          </template>
        </el-table-column>
      </el-table>

      <!-- 分页 -->
      <div style="margin-top: 16px; text-align: right">
        <el-pagination
          v-model:current-page="page"
          :page-size="pageSize"
          :total="total"
          layout="total, prev, pager, next"
          @current-change="fetchList"
        />
      </div>
    </el-card>

    <!-- 查看文档内容弹窗 -->
    <el-dialog v-model="contentVisible" :title="contentTitle" :width="dialogWidth" top="3vh" @closed="cleanupView">
      <!-- PDF：浏览器内嵌预览 -->
      <iframe
        v-if="viewMode === 'pdf'"
        :src="fileUrl"
        style="width: 100%; height: 75vh; border: none; border-radius: 4px;"
      />
      <!-- HTML：iframe 渲染 -->
      <iframe
        v-else-if="viewMode === 'html'"
        :srcdoc="contentText"
        sandbox="allow-same-origin"
        style="width: 100%; height: 75vh; border: none; border-radius: 4px;"
      />
      <!-- TXT / MD / DOCX：原格式文本 -->
      <div v-else style="max-height: 70vh; overflow-y: auto; white-space: pre-wrap; font-size: 14px; line-height: 1.8; background: #f5f7fa; padding: 20px; border-radius: 4px;">
        {{ contentText }}
      </div>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { View } from '@element-plus/icons-vue'
import { knowledgeApi } from '../api/knowledge'

const documents = ref([])
const loading = ref(false)
const page = ref(1)
const pageSize = ref(20)
const total = ref(0)

// 查看文档内容状态
const contentVisible = ref(false)
const contentTitle = ref('')
const contentText = ref('')
const viewMode = ref('text')      // 'text' | 'pdf' | 'html'
const fileUrl = ref('')           // blob URL（PDF 用）
const dialogWidth = ref('800px')  // 弹窗宽度

function cleanupView() {
  if (fileUrl.value) {
    URL.revokeObjectURL(fileUrl.value)
    fileUrl.value = ''
  }
}

onMounted(() => fetchList())

async function fetchList() {
  loading.value = true
  try {
    const res = await knowledgeApi.list(page.value, pageSize.value)
    documents.value = res.data.documents
    total.value = res.data.total
  } catch { /* 错误由拦截器处理 */ }
  finally { loading.value = false }
}

async function handleUpload(file) {
  const ext = file.name.split('.').pop().toLowerCase()
  if (!['pdf', 'docx', 'txt', 'md', 'html'].includes(ext)) {
    ElMessage.warning('不支持的文件类型，仅支持 PDF/Word/TXT/Markdown/HTML')
    return false
  }
  loading.value = true
  try {
    await knowledgeApi.upload(file)
    ElMessage.success('上传成功，系统正在处理中...')
    page.value = 1
    await fetchList()
  } catch { /* 错误由拦截器处理 */ }
  finally { loading.value = false }
  return false // 阻止默认上传行为
}

async function handleView(row) {
  // 清理上次的 blob URL
  cleanupView()

  contentTitle.value = row.filename
  const type = row.file_type.toLowerCase()

  try {
    if (type === 'pdf') {
      // PDF：获取原始文件 blob 供浏览器内嵌预览
      viewMode.value = 'pdf'
      dialogWidth.value = '900px'
      fileUrl.value = await knowledgeApi.getFileUrl(row.id)
      contentVisible.value = true
    } else if (type === 'html') {
      // HTML：获取解析后文本用 iframe srcdoc 渲染
      viewMode.value = 'html'
      dialogWidth.value = '900px'
      const res = await knowledgeApi.getContent(row.id)
      contentText.value = res.data.content
      contentVisible.value = true
    } else {
      // TXT / MD / DOCX：原格式文本展示
      viewMode.value = 'text'
      dialogWidth.value = '800px'
      const res = await knowledgeApi.getContent(row.id)
      contentText.value = res.data.content
      contentVisible.value = true
    }
  } catch {
    ElMessage.error('获取文档内容失败')
  }
}

async function handleDelete(row) {
  try {
    await ElMessageBox.confirm(`确定删除文档"${row.filename}"吗？`, '删除确认', {
      type: 'warning',
    })
  } catch {
    // 用户取消删除，直接返回
    return
  }
  try {
    await knowledgeApi.delete(row.id)
    ElMessage.success('已删除')
    await fetchList()
  } catch (e) {
    const msg = e.response?.data?.detail || '删除失败，请重试'
    ElMessage.error(msg)
  }
}

function formatSize(bytes) {
  if (!bytes) return '0 B'
  if (bytes < 1024) return bytes + ' B'
  if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + ' KB'
  return (bytes / 1024 / 1024).toFixed(1) + ' MB'
}

function formatDate(dateStr) {
  if (!dateStr) return '-'
  return new Date(dateStr).toLocaleString('zh-CN')
}

function statusType(status) {
  const map = { uploaded: 'info', chunking: 'warning', chunked: 'warning', embedding: 'warning', completed: 'success', failed: 'danger' }
  return map[status] || 'info'
}

function statusText(status) {
  const map = { uploaded: '已上传', chunking: '分段中', chunked: '已分段', embedding: '向量化中', completed: '已完成', failed: '失败' }
  return map[status] || status
}
</script>

<style scoped>
.card-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
</style>
