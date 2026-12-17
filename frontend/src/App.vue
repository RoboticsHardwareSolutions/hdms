<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import ru from 'element-plus/es/locale/lang/ru'
import en from 'element-plus/es/locale/lang/en'
import AppLayout from '@/layouts/AppLayout.vue'

// Element Plus locale follows the UI language (REQ-UI-06: ru default, en switchable).
// `el-config-provider` is registered globally by `app.use(ElementPlus)` in main.ts.
const { locale } = useI18n()
const epLocale = computed(() => (locale.value === 'ru' ? ru : en))
</script>

<template>
  <el-config-provider :locale="epLocale">
    <AppLayout>
      <router-view />
    </AppLayout>
  </el-config-provider>
</template>
