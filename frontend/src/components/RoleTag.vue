<script setup lang="ts">
import { computed } from 'vue'

// Role tag with a stable colour per role (reader/engineer/approver/admin).
const props = defineProps<{ role: string; label?: string }>()
const type = computed<'info' | 'success' | 'warning' | 'danger'>(() => {
  if (props.role === 'admin') return 'danger'
  if (props.role === 'approver') return 'warning'
  if (props.role === 'engineer') return 'success'
  return 'info'
})
</script>

<template>
  <el-tag :type="type" size="small" effect="plain">{{ label ?? role }}</el-tag>
</template>
