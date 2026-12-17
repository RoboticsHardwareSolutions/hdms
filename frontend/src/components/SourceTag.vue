<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

// Line source system (§8.5): MCAD, ECAD (схема QET), PCB (плата Altium), GENERIC, MANUAL.
const props = defineProps<{ source: string }>()
const { t, te } = useI18n()

const label = computed(() => (te(`source.${props.source}`) ? t(`source.${props.source}`) : props.source))
const type = computed<'info' | 'success' | 'warning' | 'primary'>(() => {
  if (props.source === 'MCAD') return 'success'
  if (props.source === 'ECAD' || props.source === 'PCB') return 'primary'
  if (props.source === 'MANUAL') return 'warning'
  return 'info'
})
</script>

<template>
  <el-tag :type="type" size="small" effect="plain">{{ label }}</el-tag>
</template>
