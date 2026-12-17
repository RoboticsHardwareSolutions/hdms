<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { ElMessage } from 'element-plus'
import { api, type ItemOut, type LineIn, type LineOut, type RevisionOut } from '@/api/client'
import { failureOf, type ApiFailure } from '@/api/errors'
import { splitRefDes } from '@/utils/format'
import ErrorAlert from '@/components/ErrorAlert.vue'

// Editable MANUAL lines of a draft revision (PUT …/lines replaces them as a whole, REQ-IMP-04).
// Each row: SKU or MPN, quantity, RefDes (comma-separated), note.
type DraftLine = {
  key: number
  child_sku: string
  mpn: string
  quantity: string
  ref_des: string
  note: string
  source_system: string
}

const props = defineProps<{
  modelValue: boolean
  item: ItemOut
  revision: RevisionOut
  lines: LineOut[]
}>()
const emit = defineEmits<{ 'update:modelValue': [value: boolean]; saved: [lines: LineOut[]] }>()

const { t } = useI18n()
const failure = ref<ApiFailure | null>(null)
const saving = ref(false)
const rows = reactive<{ draft: DraftLine[] }>({ draft: [] })
let nextKey = 1

const visible = computed({
  get: () => props.modelValue,
  set: (value: boolean) => emit('update:modelValue', value),
})

function emptyRow(): DraftLine {
  return { key: nextKey++, child_sku: '', mpn: '', quantity: '1', ref_des: '', note: '', source_system: 'MANUAL' }
}

watch(
  () => props.modelValue,
  (open) => {
    if (!open) return
    failure.value = null
    rows.draft = props.lines
      .filter((line) => line.source_system === 'MANUAL')
      .map((line) => ({
        key: nextKey++,
        child_sku: line.child_sku ?? '',
        mpn: line.mpn ?? '',
        quantity: String(line.quantity),
        ref_des: line.ref_des.join(', '),
        note: line.note ?? '',
        source_system: line.source_system,
      }))
    if (!rows.draft.length) rows.draft.push(emptyRow())
  },
)

function addRow(): void {
  rows.draft.push(emptyRow())
}

function removeRow(index: number): void {
  rows.draft.splice(index, 1)
}

async function save(): Promise<void> {
  const body: LineIn[] = []
  for (const row of rows.draft) {
    const childSku = row.child_sku.trim()
    const mpn = row.mpn.trim()
    if (!childSku && !mpn) continue
    const quantity = Number(row.quantity.replace(',', '.'))
    if (!Number.isFinite(quantity) || quantity <= 0) {
      failure.value = {
        status: 422,
        code: 'VALIDATION_ERROR',
        message: t('common.labels.qty'),
        details: [childSku || mpn, row.quantity],
      }
      return
    }
    const line: LineIn = { quantity, ref_des: splitRefDes(row.ref_des) }
    if (childSku) line.child_sku = childSku
    else line.mpn = mpn
    if (row.note.trim()) line.note = row.note.trim()
    body.push(line)
  }
  saving.value = true
  failure.value = null
  const { data, error, response } = await api.PUT('/api/v1/items/{sku}/revisions/{rev}/lines', {
    params: { path: { sku: props.item.sku, rev: props.revision.revision_code } },
    body,
  })
  saving.value = false
  if (data) {
    ElMessage.success(t('common.saved'))
    emit('saved', data)
    visible.value = false
  } else {
    failure.value = failureOf(error, response)
  }
}
</script>

<template>
  <el-dialog v-model="visible" :title="t('item.lines.editTitle')" width="980px" destroy-on-close>
    <p class="muted">{{ t('item.lines.editHint') }}</p>
    <el-table :data="rows.draft" size="small" border>
      <el-table-column :label="t('item.lines.skuOrMpn')" min-width="220">
        <template #default="{ row }">
          <el-input v-model="(row as DraftLine).child_sku" :placeholder="t('common.labels.sku')" />
          <el-input v-model="(row as DraftLine).mpn" :placeholder="t('common.labels.mpn')" class="second" />
        </template>
      </el-table-column>
      <el-table-column :label="t('common.labels.qty')" width="140">
        <template #default="{ row }">
          <el-input v-model="(row as DraftLine).quantity" />
        </template>
      </el-table-column>
      <el-table-column :label="t('common.labels.refdes')" width="180">
        <template #default="{ row }">
          <el-input v-model="(row as DraftLine).ref_des" placeholder="M1, M2" />
        </template>
      </el-table-column>
      <el-table-column :label="t('common.labels.note')" min-width="160">
        <template #default="{ row }">
          <el-input v-model="(row as DraftLine).note" />
        </template>
      </el-table-column>
      <el-table-column width="60">
        <template #default="{ $index }">
          <el-button link type="danger" @click="removeRow($index)">×</el-button>
        </template>
      </el-table-column>
    </el-table>
    <el-button class="add" @click="addRow">{{ t('item.lines.addChild') }}</el-button>
    <ErrorAlert :failure="failure" />
    <template #footer>
      <el-button @click="visible = false">{{ t('common.actions.cancel') }}</el-button>
      <el-button type="primary" :loading="saving" @click="save">{{ t('common.actions.save') }}</el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.second {
  margin-top: 4px;
}
.add {
  margin-top: 8px;
}
</style>
