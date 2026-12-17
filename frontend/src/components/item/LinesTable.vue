<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import type { LineOut } from '@/api/client'
import SourceTag from '@/components/SourceTag.vue'

// Read-only structure lines of a revision: SKU/MPN, name, qty, UoM, source, RefDes, note.
defineProps<{ lines: LineOut[] }>()
const { t } = useI18n()
</script>

<template>
  <el-table :data="lines" size="small" border :empty-text="t('item.lines.empty')">
    <el-table-column :label="t('common.labels.sku')" min-width="160">
      <template #default="{ row }">
        <router-link v-if="(row as LineOut).child_sku" :to="{ name: 'item', params: { sku: (row as LineOut).child_sku } }" class="mono">
          {{ (row as LineOut).child_sku }}
        </router-link>
        <span v-else class="mono">{{ (row as LineOut).mpn }}</span>
      </template>
    </el-table-column>
    <el-table-column :label="t('common.labels.name')" min-width="200">
      <template #default="{ row }">
        {{ (row as LineOut).child_name ?? (row as LineOut).component_description }}
      </template>
    </el-table-column>
    <el-table-column :label="t('common.labels.qty')" width="100" prop="quantity" />
    <el-table-column :label="t('common.labels.uom')" width="80" prop="uom" />
    <el-table-column :label="t('tree.columns.source')" width="130">
      <template #default="{ row }">
        <SourceTag :source="(row as LineOut).source_system" />
      </template>
    </el-table-column>
    <el-table-column :label="t('common.labels.refdes')" min-width="140">
      <template #default="{ row }">
        {{ (row as LineOut).ref_des.join(', ') }}
      </template>
    </el-table-column>
    <el-table-column :label="t('common.labels.note')" min-width="140" prop="note" />
  </el-table>
</template>

<style scoped>
.mono {
  font-family: ui-monospace, Menlo, Consolas, monospace;
}
</style>
