<template>
  <div class="app-container">
    <!-- 侧边栏：导航 + 最近对话 + 用户 -->
    <aside class="sidebar">
      <div class="logo" @click="$router.push('/')">📚 RAG <span>知识库</span></div>
      <el-button type="primary" class="new-btn" @click="$router.push('/qa')">
        <el-icon><Plus /></el-icon>&nbsp;新建对话
      </el-button>
      <nav class="nav">
        <router-link to="/qa" :class="{ on: activeMenu === '/qa' }"><el-icon><ChatDotRound /></el-icon>智能问答</router-link>
        <router-link to="/knowledge" :class="{ on: activeMenu === '/knowledge' }"><el-icon><FolderOpened /></el-icon>知识库管理</router-link>
        <router-link to="/conversations" :class="{ on: route.path === '/conversations' }"><el-icon><List /></el-icon>历史对话</router-link>
      </nav>
      <div class="sec">最近对话</div>
      <div class="recent">
        <div
          v-for="c in recent"
          :key="c.id"
          class="conv"
          :class="{ on: route.params.id == c.id }"
          :title="c.title"
          @click="$router.push(`/conversations/${c.id}`)"
        >{{ c.title }}</div>
      </div>
      <el-dropdown @command="handleCommand" trigger="click" placement="top-start">
        <div class="user">
          <div class="av">{{ (userStore.user?.username || '?')[0].toUpperCase() }}</div>
          <div>
            <div class="uname">{{ userStore.user?.username || '未登录' }}</div>
            <div class="urole">{{ userStore.user?.role === 'admin' ? '管理员' : '普通用户' }}</div>
          </div>
        </div>
        <template #dropdown>
          <el-dropdown-menu>
            <el-dropdown-item command="password">修改密码</el-dropdown-item>
            <el-dropdown-item command="logout" divided>退出登录</el-dropdown-item>
          </el-dropdown-menu>
        </template>
      </el-dropdown>
    </aside>

    <!-- 页面内容；对话详情页和新对话页自己管理布局，不加内边距 -->
    <main class="main-content" :class="{ flush: ['ConversationDetail', 'QA'].includes(route.name) }">
      <router-view />
    </main>
  </div>

  <!-- 修改密码对话框 -->
  <el-dialog v-model="showPasswordDialog" title="修改密码" width="400px">
    <el-form :model="passwordForm" :rules="passwordRules" ref="passwordFormRef">
      <el-form-item label="旧密码" prop="oldPassword">
        <el-input v-model="passwordForm.oldPassword" type="password" show-password />
      </el-form-item>
      <el-form-item label="新密码" prop="newPassword">
        <el-input v-model="passwordForm.newPassword" type="password" show-password />
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="showPasswordDialog = false">取消</el-button>
      <el-button type="primary" @click="changePassword">确认修改</el-button>
    </template>
  </el-dialog>
</template>

<script setup>
import { ref, computed, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { useUserStore } from '../stores/user'
import { authApi } from '../api/auth'
import { conversationsApi } from '../api/conversations'

const route = useRoute()
const router = useRouter()
const userStore = useUserStore()

const showPasswordDialog = ref(false)

const activeMenu = computed(() => {
  const path = route.path
  if (path.startsWith('/conversations')) return '/conversations'
  return path
})

const passwordForm = ref({ oldPassword: '', newPassword: '' })
const passwordFormRef = ref(null)
const passwordRules = {
  oldPassword: [{ required: true, message: '请输入旧密码', trigger: 'blur' }],
  newPassword: [
    { required: true, message: '请输入新密码', trigger: 'blur' },
    { min: 6, message: '密码至少6位', trigger: 'blur' },
  ],
}

function handleCommand(cmd) {
  if (cmd === 'logout') {
    userStore.logout()
    router.push('/login')
  } else if (cmd === 'password') {
    showPasswordDialog.value = true
  }
}

async function changePassword() {
  const valid = await passwordFormRef.value.validate().catch(() => false)
  if (!valid) return
  try {
    await authApi.changePassword(passwordForm.value.oldPassword, passwordForm.value.newPassword)
    ElMessage.success('密码修改成功')
    showPasswordDialog.value = false
    passwordForm.value = { oldPassword: '', newPassword: '' }
  } catch { /* 错误由拦截器处理 */ }
}

// 最近对话：路由变化时刷新（新建或提问后标题可能变化）
const recent = ref([])
async function loadRecent() {
  try {
    const res = await conversationsApi.list(1, 15)
    recent.value = res.data.conversations
  } catch { /* 错误由拦截器处理 */ }
}
watch(() => route.fullPath, loadRecent, { immediate: true })

// 初始化用户信息
userStore.fetchUser()
</script>

<style scoped>
.app-container { height: 100vh; display: flex; }
.sidebar {
  width: 248px; flex: none; background: #fff; border-right: 1px solid #e5e7eb;
  display: flex; flex-direction: column; padding: 16px 12px; box-sizing: border-box;
}
.logo { font-weight: 700; font-size: 16px; padding: 4px 8px 16px; cursor: pointer; }
.logo span { color: #1e4fa8; }
.new-btn { width: 100%; height: 38px; margin-bottom: 16px; }
.nav a {
  display: flex; align-items: center; gap: 8px; padding: 9px 10px; border-radius: 6px;
  color: #374151; text-decoration: none; margin-bottom: 2px; font-size: 14px;
}
.nav a.on, .nav a:hover { background: #eaf1fb; color: #1e4fa8; }
.sec { font-size: 12px; color: #9ca3af; margin: 18px 10px 6px; }
.recent { flex: 1; overflow: auto; }
.conv {
  padding: 8px 10px; border-radius: 6px; font-size: 14px; color: #374151; cursor: pointer;
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
}
.conv:hover, .conv.on { background: #f3f4f6; color: #111827; }
.user {
  display: flex; align-items: center; gap: 10px; padding: 10px; width: 224px; box-sizing: border-box;
  border-top: 1px solid #e5e7eb; cursor: pointer;
}
.av {
  width: 30px; height: 30px; border-radius: 50%; background: #1e4fa8; color: #fff;
  display: grid; place-items: center; font-weight: 600;
}
.uname { color: #111827; font-size: 14px; }
.urole { font-size: 12px; color: #9ca3af; }
.main-content { flex: 1; min-width: 0; overflow: auto; padding: 20px; background: #f5f6f8; }
.main-content.flush { padding: 0; overflow: hidden; }
</style>
