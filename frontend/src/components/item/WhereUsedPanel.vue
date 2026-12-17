<script setup lang="ts">
import { ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { api, type WhereUsedLineOut, type WhereUsedOut } from '@/api/client'
import { failureOf, type ApiFailure } from '@/api/errors'
import { formatDate } from '@/utils/format'
import ErrorAlert from '@/components/ErrorAlert.vue'
import SourceTag from '@/components/SourceTag.vue'
import StatusTag from '@/components/StatusTag.vue'

// Where used (REQ-EXP-03): parent revisions containing the item, product lines, chains up to P.
const props = defineProps<{ sku: string; kind?: 'item' | 'component' }>()
const { t, locale } = useI18n()

const data = ref<WhereUsedOut | null>(null)
const failure = ref<ApiFailure | null>(null)
const loading = ref(false)

async function load(): Promise<void> {
  loading.value = true
  failure.value = null
  const result =
    props.kind === 'component'
      ? await api.GET('/api/v1/components/{mpn}/where-used', { params: { path: { mpn: props.sku } } })
      : await api.GET('/api/v1/items/{sku}/where-used', { params: { path: { sku: props.sku } } })
  loading.value = false
  if (result.data) data.value = result.data
  else failure.value = failureOf(result.error, result.response)
}

watch(() => [props.sku, props.kind], load, { immediate: true })

defineExpose({ load })
</script>

<template>
  <div>
    <ErrorAlert :failure="failure" />
    <div v-loading="loading">
      <p v-if="data && !data.lines.length && !data.products.length" class="muted">{{ t('item.whereUsed.empty') }}</p>
      <template v-if="data">
        <h3>{{ t('common.labels.lines') }}</h3>
        <el-table :data="data.lines" size="small" border :empty-text="t('common.empty')">
          <el-table-column :label="t('common.labels.parent')" min-width="200">
            <template #default="{ row }">
              <router-link :to="{ name: 'item', params: { sku: (row as WhereUsedLineOut).parent_sku } }" class="mono">
                {{ (row as WhereUsedLineOut).parent_sku }}
              </router-link>
              <span class="muted"> · {{ (row as WhereUsedLineOut).parent_name }}</span>
            </template>
          </el-table-column>
          <el-table-column :label="t('common.labels.revision')" width="80">
            <template #default="{ row }">
              <router-link :to="{ name: 'item', params: { sku: (row as WhereUsedLineOut).parent_sku }, query: { rev: (row as WhereUsedLineOut).revision_code } }">
                {{ (row as WhereUsedLineOut).revision_code }}
              </router-link>
            </template>
          </el-table-column>
          <el-table-column :label="t('common.labels.status')" width="140">
            <template #default="{ row }">
              <StatusTag :status="(row as WhereUsedLineOut).revision_status" />
            </template>
          </el-table-column>
          <el-table-column :label="t('common.labels.qty')" width="90" prop="quantity" />
          <el-table-column :label="t('tree.columns.source')" width="130">
            <template #default="{ row }">
              <SourceTag :source="(row as WhereUsedLineOut).source_system" />
            </template>
          </el-table-column>
          <el-table-column :label="t('common.labels.refdes')" min-width="140">
            <template #default="{ row }">{{ (row as WhereUsedLineOut).ref_des.join(', ') }}</template>
          </el-table-column>
        </el-table>

        <template v-if="data.products.length">
          <h3>{{ t('common.labels.products') }}</h3>
          <el-table :data="data.products" size="small" border>
            <el-table-column :label="t('common.labels.parent')" min-width="200">
              <template #default="{ row }">
                <router-link :to="{ name: 'item', params: { sku: row.product_sku } }" class="mono">{{ row.product_sku }}</router-link>
                <span class="muted"> · {{ row.product_name }}</span>
              </template>
            </el-table-column>
            <el-table-column :label="t('common.labels.qty')" width="90" prop="quantity" />
            <el-table-column :label="t('common.labels.rule')" min-width="160" prop="selection_rule" />
            <el-table-column :label="t('common.labels.validFrom')" width="130">
              <template #default="{ row }">{{ formatDate(row.valid_from, locale) }}</template>
            </el-table-column>
            <el-table-column :label="t('common.labels.validTo')" width="130">
              <template #default="{ row }">{{ formatDate(row.valid_to, locale) }}</template>
            </el-table-column>
          </el-table>
        </template>

        <template v-if="data.chains.length">
          <h3>{{ t('common.labels.chains') }}</h3>
          <ul class="chains">
            <li v-for="(chain, index) in data.chains" :key="index" class="mono">{{ chain.join(' → ') }}</li>
          </ul>
        </template>
        <p v-else-if="data.lines.length" class="muted">{{ t('item.whereUsed.noChains') }}</p>
      </template>
    </div>
  </div>
</template>

<style scoped>
h3 {
  font-size: 15px;
  margin: 12px 0 6px;
}
.mono {
  font-family: ui-monospace, Menlo, Consolas, monospace;
}
.chains {
  padding-left: 18px;
}
</style>
