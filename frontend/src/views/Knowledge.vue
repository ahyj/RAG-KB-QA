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
        <el-table-column prop="id" label="ID" width="70" />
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
        <el-table-column label="操作" width="80" fixed="right">
          <template #default="{ row }">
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
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { knowledgeApi } from '../api/knowledge'

const documents = ref([])
const loading = ref(false)
const page = ref(1)
const pageSize = ref(20)
const total = ref(0)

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
