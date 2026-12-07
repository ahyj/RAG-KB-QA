import { createRouter, createWebHistory } from 'vue-router'

const routes = [
  {
    path: '/login',
    name: 'Login',
    component: () => import('../views/Login.vue'),
  },
  {
    path: '/register',
    name: 'Register',
    component: () => import('../views/Register.vue'),
  },
  {
    path: '/',
    component: () => import('../components/AppLayout.vue'),
    redirect: '/qa',
    children: [
      {
        path: 'qa',
        name: 'QA',
        component: () => import('../views/ConversationDetail.vue'),
      },
      {
        path: 'knowledge',
        name: 'Knowledge',
        component: () => import('../views/Knowledge.vue'),
      },
      {
        path: 'conversations',
        name: 'Conversations',
        component: () => import('../views/Conversations.vue'),
      },
      {
        path: 'conversations/:id',
        name: 'ConversationDetail',
        component: () => import('../views/ConversationDetail.vue'),
      },
    ],
  },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
})

// 路由守卫：未登录跳转登录页
router.beforeEach((to, from, next) => {
  const token = localStorage.getItem('access_token')
  const publicPages = ['/login', '/register']
  if (!token && !publicPages.includes(to.path)) {
    next('/login')
  } else if (token && publicPages.includes(to.path)) {
    next('/')
  } else {
    next()
  }
})

export default router
