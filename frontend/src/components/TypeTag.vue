<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

// Item type Y (§4): P product, A assembly, D part, E electrical, B board, C cable, G manual.
const props = defineProps<{ type: string }>()
const { t, te } = useI18n()

const label = computed(() => (te(`types.${props.type}`) ? t(`types.${props.type}`) : props.type))
const kind = computed<'success' | 'warning' | 'info' | 'primary'>(() => {
  if (props.type === 'P') return 'success'
  if (props.type === 'A') return 'warning'
  if (props.type === 'D') return 'info'
  return 'primary'
})
</script>

<template>
  <el-tag :type="kind" size="small" effect="plain">{{ type }} · {{ label }}</el-tag>
</template>
