<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import BomTreeTable from '@/components/BomTreeTable.vue'
import { bomTree } from '@/mock/bom'

// Evaluation of Element Plus tree-table for the configurator / reconciliation UI (plan §3).
const { t } = useI18n()
</script>

<template>
  <div class="page">
    <h1>{{ t('tree.title') }}</h1>
    <p class="muted">{{ t('tree.subtitle') }}</p>
    <BomTreeTable :data="bomTree" />
  </div>
</template>
