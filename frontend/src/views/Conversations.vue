<template>
  <div class="conversations-page">
    <el-card>
      <template #header>
        <div class="card-header">
          <span>会话记录</span>
          <el-button type="primary" @click="handleCreate">
            <el-icon><Plus /></el-icon> 新建对话
          </el-button>
        </div>
      </template>

      <el-table :data="conversations" v-loading="loading" stripe @row-click="handleRowClick" style="cursor: pointer;">
        <el-table-column prop="id" label="ID" width="70" />
        <el-table-column prop="title" label="标题" min-width="250" />
        <el-table-column prop="message_count" label="消息数" width="100" />
        <el-table-column prop="created_at" label="创建时间" width="180">
          <template #default="{ row }">
            {{ formatDate(row.created_at) }}
          </template>
        </el-table-column>
        <el-table-column prop="updated_at" label="最后活跃" width="180">
          <template #default="{ row }">
            {{ formatDate(row.updated_at) }}
          </template>
        </el-table-column>
        <el-table-column label="操作" width="150" fixed="right">
          <template #default="{ row }">
            <el-button size="small" text type="primary" @click.stop="handleRename(row)">
              <el-icon><Edit /></el-icon>
            </el-button>
            <el-button size="small" text type="danger" @click.stop="handleDelete(row)">
              <el-icon><Delete /></el-icon>
            </el-button>
          </template>
        </el-table-column>
      </el-table>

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
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { conversationsApi } from '../api/conversations'

const router = useRouter()

const conversations = ref([])
const loading = ref(false)
const page = ref(1)
const pageSize = ref(20)
const total = ref(0)

onMounted(() => fetchList())

async function fetchList() {
  loading.value = true
  try {
    const res = await conversationsApi.list(page.value, pageSize.value)
    conversations.value = res.data.conversations
    total.value = res.data.total
  } catch { /* handled */ }
  finally { loading.value = false }
}

async function handleCreate() {
  try {
    const res = await conversationsApi.create()
    router.push(`/conversations/${res.data.id}`)
  } catch { /* handled */ }
}

function handleRowClick(row) {
  router.push(`/conversations/${row.id}`)
}

async function handleRename(row) {
  try {
    const { value } = await ElMessageBox.prompt('请输入新标题', '重命名', {
      inputValue: row.title,
    })
    if (value) {
      await conversationsApi.rename(row.id, value)
      ElMessage.success('已重命名')
      await fetchList()
    }
  } catch { /* 用户取消 */ }
}

async function handleDelete(row) {
  try {
    await ElMessageBox.confirm(`确定删除会话"${row.title}"吗？`, '删除确认', { type: 'warning' })
    await conversationsApi.delete(row.id)
    ElMessage.success('已删除')
    await fetchList()
  } catch { /* 用户取消 */ }
}

function formatDate(dateStr) {
  if (!dateStr) return '-'
  return new Date(dateStr).toLocaleString('zh-CN')
}
</script>

<style scoped>
.card-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
</style>
