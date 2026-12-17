<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import type { BomNode, BomSource } from '@/mock/bom'

// `el-table` with `tree-props` renders the nested BOM (children → expandable rows).
defineProps<{ data: BomNode[] }>()
const { t } = useI18n()

const sourceTagType: Record<BomSource, 'primary' | 'success' | 'warning' | 'info'> = {
  MCAD: 'primary',
  ECAD_QET: 'success',
  ECAD_ALTIUM: 'warning',
  MANUAL: 'info',
}
</script>

<template>
  <el-table :data="data" row-key="id" :tree-props="{ children: 'children' }" default-expand-all border>
    <el-table-column :label="t('tree.columns.sku')" min-width="200">
      <template #default="{ row }">
        <code class="mono">{{ row.sku ?? row.mpn }}</code>
      </template>
    </el-table-column>

    <el-table-column prop="name" :label="t('tree.columns.name')" min-width="240" />

    <el-table-column :label="t('tree.columns.qty')" width="110" align="right">
      <template #default="{ row }">{{ row.qty }} {{ row.uom }}</template>
    </el-table-column>

    <el-table-column :label="t('tree.columns.source')" width="150">
      <template #default="{ row }">
        <el-tag :type="sourceTagType[row.source as BomSource]" size="small">{{ t('source.' + row.source) }}</el-tag>
      </template>
    </el-table-column>

    <el-table-column :label="t('tree.columns.refdes')" min-width="140">
      <template #default="{ row }">
        <span class="mono">{{ row.refDes.join(', ') }}</span>
      </template>
    </el-table-column>

    <el-table-column :label="t('tree.columns.mergeRule')" width="140">
      <template #default="{ row }">{{ row.mergeRule ?? '' }}</template>
    </el-table-column>

    <el-table-column :label="t('tree.columns.rule')" min-width="240">
      <template #default="{ row }">
        <code v-if="row.rule">{{ row.rule }}</code>
      </template>
    </el-table-column>

    <el-table-column :label="t('tree.columns.warnings')" min-width="160">
      <template #default="{ row }">
        <el-tag v-for="warning in row.warnings" :key="warning" type="warning" size="small" class="warning">
          {{ warning }}
        </el-tag>
      </template>
    </el-table-column>
  </el-table>
</template>

<style scoped>
.mono {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
}
.warning {
  margin-right: 4px;
}
</style>
