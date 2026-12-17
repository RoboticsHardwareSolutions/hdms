<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import type { ApiFailure } from '@/api/errors'

// Error contract REQ-API-01 rendered as an el-alert: message + details list; 0 = network failure.
const props = defineProps<{ failure: ApiFailure | null; fallback?: string }>()
const { t } = useI18n()

const visible = computed(() => props.failure !== null)
const title = computed(() => {
  if (!props.failure) return ''
  const base = props.failure.message || props.fallback || t('errors.generic')
  if (props.failure.status === 0) return t('errors.network')
  return props.failure.code ? `[${props.failure.code}] ${base}` : base
})
</script>

<template>
  <el-alert v-if="visible && failure" type="error" show-icon :closable="false" class="error-alert">
    <template #title>{{ title }}</template>
    <ul v-if="failure.details.length" class="error-details">
      <li v-for="(detail, index) in failure.details" :key="index">{{ detail }}</li>
    </ul>
  </el-alert>
</template>

<style scoped>
.error-alert {
  margin-bottom: 12px;
}
.error-details {
  margin: 4px 0 0;
  padding-left: 18px;
}
</style>
