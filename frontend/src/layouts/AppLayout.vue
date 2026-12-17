<script setup lang="ts">
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { LOCALES, setLocale, type Locale } from '@/i18n'
import { useAuthStore } from '@/stores/auth'
import RoleTag from '@/components/RoleTag.vue'

// Header: title, main menu, current user with roles + logout, and the ru/en switcher (REQ-UI-06).
// Public pages (login) get a bare layout without the menu.
const { t, locale } = useI18n()
const route = useRoute()
const router = useRouter()
const auth = useAuthStore()

const bare = computed(() => route.meta.public === true)
const roleLabels = computed(() => {
  const labels: Record<string, string> = {}
  for (const role of auth.principal?.roles ?? []) {
    labels[role] = t(`roles.${role}`)
  }
  return labels
})

function switchLocale(target: Locale): void {
  setLocale(target)
}

async function logout(): Promise<void> {
  await auth.logout()
  await router.push({ name: 'login' })
}
</script>

<template>
  <el-container class="layout">
    <el-header v-if="!bare" class="layout-header">
      <span class="layout-title">{{ t('app.title') }}</span>
      <el-menu class="layout-menu" mode="horizontal" router :ellipsis="false" :default-active="route.path">
        <el-menu-item index="/">{{ t('nav.home') }}</el-menu-item>
        <el-menu-item index="/items">{{ t('nav.items') }}</el-menu-item>
        <el-menu-item v-if="auth.isEngineer" index="/generate">{{ t('nav.generate') }}</el-menu-item>
        <el-menu-item index="/components">{{ t('nav.components') }}</el-menu-item>
        <el-menu-item index="/tokens">{{ t('nav.tokens') }}</el-menu-item>
        <el-menu-item v-if="auth.isAdmin" index="/admin">{{ t('nav.admin') }}</el-menu-item>
        <el-menu-item index="/tree-demo">{{ t('nav.treeDemo') }}</el-menu-item>
      </el-menu>
      <span v-if="auth.principal" class="layout-user">
        <span class="layout-user-name">{{ auth.principal.full_name || auth.principal.login }}</span>
        <span class="layout-user-login">{{ auth.principal.login }}</span>
        <RoleTag v-for="role in auth.principal.roles" :key="role" :role="role" :label="roleLabels[role]" />
        <el-button size="small" text type="primary" @click="logout">{{ t('common.actions.logout') }}</el-button>
      </span>
      <span class="layout-lang" :aria-label="t('lang.label')">
        <el-button
          v-for="item in LOCALES"
          :key="item"
          size="small"
          :type="locale === item ? 'primary' : 'default'"
          @click="switchLocale(item)"
        >
          {{ t('lang.' + item) }}
        </el-button>
      </span>
    </el-header>
    <el-main class="layout-main">
      <slot />
    </el-main>
  </el-container>
</template>

<style scoped>
.layout {
  min-height: 100vh;
}
.layout-header {
  display: flex;
  align-items: center;
  gap: 24px;
  border-bottom: 1px solid var(--el-border-color);
}
.layout-title {
  font-weight: 600;
  font-size: 18px;
}
.layout-menu {
  border-bottom: none;
  flex: 1;
}
.layout-user {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
}
.layout-user-name {
  font-weight: 500;
}
.layout-user-login {
  color: var(--el-text-color-secondary);
}
.layout-lang {
  display: inline-flex;
  gap: 8px;
}
</style>
