<script setup lang="ts">
import { useRoute } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { LOCALES, setLocale, type Locale } from '@/i18n'

// Header: title, main menu and the ru/en switcher (REQ-UI-06). Choice persists in localStorage.
const { t, locale } = useI18n()
const route = useRoute()

function switchLocale(target: Locale): void {
  setLocale(target)
}
</script>

<template>
  <el-container class="layout">
    <el-header class="layout-header">
      <span class="layout-title">{{ t('app.title') }}</span>
      <el-menu class="layout-menu" mode="horizontal" router :ellipsis="false" :default-active="route.path">
        <el-menu-item index="/">{{ t('nav.home') }}</el-menu-item>
        <el-menu-item index="/tree-demo">{{ t('nav.treeDemo') }}</el-menu-item>
      </el-menu>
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
.layout-lang {
  display: inline-flex;
  gap: 8px;
}
</style>
