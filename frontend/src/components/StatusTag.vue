<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

// Revision status (REQ-UI-06): English codes are stored in the DB, labels follow the UI language.
const props = defineProps<{ status: string }>()
const { t, te } = useI18n()

const label = computed(() => (te(`statuses.${props.status}`) ? t(`statuses.${props.status}`) : props.status))
const type = computed<'info' | 'success' | 'warning'>(() => {
  if (props.status === 'Approved') return 'success'
  if (props.status === 'Obsolete') return 'warning'
  return 'info'
})
</script>

<template>
  <el-tag :type="type" size="small">{{ label }}</el-tag>
</template>
