<script setup lang="ts">
import { ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { api, type AuditOut } from '@/api/client'
import { failureOf, type ApiFailure } from '@/api/errors'
import { formatDateTime } from '@/utils/format'
import ErrorAlert from '@/components/ErrorAlert.vue'

// Item audit log (REQ-NF-04, REQ-UI-01): who, when, action, payload.
const props = defineProps<{ sku: string }>()
const { t, locale } = useI18n()

const rows = ref<AuditOut[]>([])
const failure = ref<ApiFailure | null>(null)
const loading = ref(false)

async function load(): Promise<void> {
  loading.value = true
  failure.value = null
  const { data, error, response } = await api.GET('/api/v1/items/{sku}/audit', {
    params: { path: { sku: props.sku } },
  })
  loading.value = false
  if (data) rows.value = data
  else failure.value = failureOf(error, response)
}

watch(() => props.sku, load, { immediate: true })

defineExpose({ load })
</script>

<template>
  <div>
    <ErrorAlert :failure="failure" />
    <el-table v-loading="loading" :data="rows" size="small" border :empty-text="t('item.audit.empty')">
      <el-table-column :label="t('common.labels.date')" width="150">
        <template #default="{ row }">{{ formatDateTime((row as AuditOut).at, locale) }}</template>
      </el-table-column>
      <el-table-column :label="t('common.labels.user')" width="100">
        <template #default="{ row }">{{ (row as AuditOut).user_id ?? '—' }}</template>
      </el-table-column>
      <el-table-column :label="t('common.labels.type')" width="140" prop="entity" />
      <el-table-column :label="t('common.labels.action')" width="160" prop="action" />
      <el-table-column :label="t('common.labels.payload')" min-width="300">
        <template #default="{ row }">
          <pre class="payload">{{ JSON.stringify((row as AuditOut).payload ?? {}, null, 1) }}</pre>
        </template>
      </el-table-column>
    </el-table>
  </div>
</template>

<style scoped>
.payload {
  margin: 0;
  font-size: 11px;
  white-space: pre-wrap;
  word-break: break-word;
}
</style>
