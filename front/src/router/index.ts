import { createRouter, createWebHistory } from 'vue-router'
import LoginView from '../views/LoginView.vue'
import { resolvePostLoginPath } from '../utils/redirect'

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    {
    	path: '/',
    	redirect: '/login'
    },
	{
		path: '/login',
		name: 'login',
		component: LoginView,
		meta: { public: true }
	},
	{
		path: '/home',
		name: 'home',
		component: () => import('../views/HomeView.vue'),
		// 免登录试玩：匿名访客可进广场只看公开作品
		meta: { public: true }
	},
	{
		path: '/ai',
		name: 'ai',
		component: () => import('../views/AiView.vue'),
	},
	{
		path: '/individual',
		name: 'individual',
		component: () => import('../views/IndividualView.vue'),
	},
	{
		path: '/store',
		name: 'store',
		component: () => import('../views/MarketView.vue'),
	},
	{
	    path: '/project/:projectId',
	    name: 'ProjectView',
	    component: () => import('../views/ProjectView.vue'),
	    // 路由参数天然是字符串，这里转成数字，和组件声明的 Number 对齐
	    props: (route) => ({ projectId: Number(route.params.projectId) || 0 })
	},
	{
		path: '/work/:projectId',
		name: 'WorkDetail',
		component: () => import('../views/WorkDetailView.vue'),
		props: (route) => ({ projectId: Number(route.params.projectId) || 0 }),
		// 免登录试玩：公开作品的详情页允许匿名访问
		meta: { public: true }
	},
	{
	    path: '/view/:projectId',
	    name: 'View',
	    component: () => import('../views/ExportProject.vue'),
	    props: true, // 允许将路由参数作为组件的 props 传递
	    // 免登录试玩：公开作品允许匿名直接打开播放器
	    meta: { public: true }
	},
	{
	    path: '/create/:projectId',
	    name: 'CreateView',
	    component: () => import('../views/CreateView.vue')
	},
	{
		// 兜底 404：未知路径不再被守卫踢回登录页
		path: '/:pathMatch(.*)*',
		name: 'NotFound',
		component: () => import('../views/NotFoundView.vue'),
		meta: { public: true }
	}
  ]
})

// 全局路由守卫：meta.public 的页面（登录、广场、公开试玩）不要求登录；
// 其余页面未登录一律回登录页（带回跳地址）；已登录不再停留在登录页
router.beforeEach((to) => {
	const token = localStorage.getItem('token')
	if (to.path === '/login' && token) {
		return resolvePostLoginPath(to.query.redirect)
	}
	if (!to.meta.public && !token) {
		return { path: '/login', query: { redirect: to.fullPath } }
	}
	return true
})

export default router
