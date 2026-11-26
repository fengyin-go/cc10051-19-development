import { createRouter, createWebHistory } from 'vue-router'

import Overview from '@/views/Overview.vue'
import DelayBoardView from '@/views/DelayBoardView.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    { path: '/delay-board', name: 'delay-board', component: DelayBoardView },
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router
