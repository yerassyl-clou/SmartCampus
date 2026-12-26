// Only load static JavaScript here. No private data is prefetched:
// ProtectedPage still requires a fresh server-verified session.
export const loadServicePage = () => import('./ServicePage.jsx')
export const loadCourseChat = () => import('../chat/ServiceCourseChat.jsx')
export const loadServiceAdmin = () => import('../admin/ServiceAdmin.jsx')

export function warmServicePage(routeId) {
  void loadServicePage().catch(() => {})
  if (routeId === 'course' || routeId === 'thread') void loadCourseChat().catch(() => {})
  if (routeId === 'admin') void loadServiceAdmin().catch(() => {})
}
