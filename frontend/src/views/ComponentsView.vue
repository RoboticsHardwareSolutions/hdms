<script setup lang="ts">
import { onMounted, reactive, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { ElMessage } from 'element-plus'
import { api, type ComponentIn, type ComponentOut, type ComponentPatch, type PageMeta } from '@/api/client'
import { failureOf, type ApiFailure } from '@/api/errors'
import { useAuthStore } from '@/stores/auth'
import { formatDateTime, UOMS } from '@/utils/format'
import ErrorAlert from '@/components/ErrorAlert.vue'
import WhereUsedPanel from '@/components/item/WhereUsedPanel.vue'

// Component catalog (REQ-ART-08, 09): search by MPN/description, create and edit components,
// "where used" per component. MPN is normalized on the server (trim, upper case).
const props = defineProps<{ mpn?: string }>()
const { t, locale } = useI18n()
const auth = useAuthStore()

const items = ref<ComponentOut[]>([])
const meta = ref<PageMeta>({ total: 0, limit: 50, offset: 0 })
const failure = ref<ApiFailure | null>(null)
const loading = ref(false)
const q = ref('')
const page = ref(1)
const pageSize = ref(50)
const selected = ref<string | null>(props.mpn ?? null)

const dialog = reactive<{ open: boolean; editing: ComponentOut | null }>({ open: false, editing: null })
const form = reactive<ComponentIn>({ mpn: '', description: '', manufacturer: null, uom: 'шт', analogs: [], attrs: {} })
const formFailure = ref<ApiFailure | null>(null)
const saving = ref(false)

async function load(): Promise<void> {
  loading.value = true
  failure.value = null
  const { data, error, response } = await api.GET('/api/v1/components', {
    params: { query: { q: q.value.trim() || undefined, limit: pageSize.value, offset: (page.value - 1) * pageSize.value } },
  })
  loading.value = false
  if (data) {
    items.value = data.items
    meta.value = data.meta
  } else {
    failure.value = failureOf(error, response)
  }
}

onMounted(async () => {
  if (props.mpn) {
    q.value = props.mpn
    selected.value = props.mpn
  }
  await load()
})

watch([page, pageSize], () => {
  void load()
})

function search(): void {
  page.value = 1
  void load()
}

function openCreate(): void {
  formFailure.value = null
  Object.assign(form, { mpn: '', description: '', manufacturer: null, uom: 'шт', analogs: [], attrs: {} })
  dialog.editing = null
  dialog.open = true
}

function openEdit(row: ComponentOut): void {
  formFailure.value = null
  Object.assign(form, {
    mpn: row.mpn,
    description: row.description,
    manufacturer: row.manufacturer,
    uom: row.uom,
    analogs: [...row.analogs],
    attrs: { ...row.attrs },
  })
  dialog.editing = row
  dialog.open = true
}

async function save(): Promise<void> {
  formFailure.value = null
  saving.value = true
  if (dialog.editing) {
    const body: ComponentPatch = {
      description: form.description.trim(),
      manufacturer: form.manufacturer,
      uom: form.uom,
      analogs: form.analogs,
      attrs: form.attrs,
    }
    const { error, response } = await api.PATCH('/api/v1/components/{mpn}', {
      params: { path: { mpn: dialog.editing.mpn } },
      body,
    })
    saving.value = false
    if (response.ok) {
      ElMessage.success(t('common.saved'))
      dialog.open = false
      await load()
    } else {
      formFailure.value = failureOf(error, response)
    }
    return
  }
  const { data, error, response } = await api.POST('/api/v1/components', {
    body: { ...form, mpn: form.mpn.trim(), description: form.description.trim() },
  })
  saving.value = false
  if (data) {
    ElMessage.success(`${t('common.created')}: ${data.mpn}`)
    dialog.open = false
    await load()
  } else {
    formFailure.value = failureOf(error, response)
  }
}

const analogText = ref('')
watch(dialog, () => {
  if (dialog.open) analogText.value = (form.analogs ?? []).join(', ')
})

function applyAnalogs(): void {
  form.analogs = analogText.value
    .split(',')
    .map((s) => s.trim())
    .filter((s) => s.length > 0)
}
</script>

<template>
  <div class="page">
    <h1>{{ t('components.title') }}</h1>
    <p class="muted">{{ t('components.subtitle') }}</p>

    <el-form inline class="filters" @submit.prevent="search">
      <el-form-item :label="t('common.labels.search')">
        <el-input v-model="q" clearable :placeholder="t('common.labels.mpn') + ' / ' + t('common.labels.description')" @keyup.enter="search" @clear="search" />
      </el-form-item>
      <el-form-item>
        <el-button type="primary" @click="search">{{ t('common.actions.search') }}</el-button>
      </el-form-item>
      <el-form-item>
        <el-button v-if="auth.isEngineer" type="success" @click="openCreate">{{ t('common.actions.create') }}</el-button>
      </el-form-item>
    </el-form>

    <ErrorAlert :failure="failure" />

    <el-table v-loading="loading" :data="items" border stripe @row-click="(row: ComponentOut) => (selected = row.mpn)">
      <el-table-column :label="t('common.labels.mpn')" min-width="200">
        <template #default="{ row }"><span class="mono">{{ row.mpn }}</span></template>
      </el-table-column>
      <el-table-column prop="description" :label="t('common.labels.description')" min-width="240" />
      <el-table-column prop="manufacturer" :label="t('common.labels.manufacturer')" min-width="140" />
      <el-table-column :label="t('common.labels.uom')" width="90">
        <template #default="{ row }">{{ row.uom }}</template>
      </el-table-column>
      <el-table-column :label="t('common.labels.analogs')" min-width="160">
        <template #default="{ row }"><span class="mono">{{ row.analogs.join(', ') }}</span></template>
      </el-table-column>
      <el-table-column :label="t('common.labels.mechatronic')" width="130">
        <template #default="{ row }">
          <el-tag v-if="row.is_mechatronic" type="success" size="small">{{ t('common.labels.mechatronic') }}</el-tag>
          <span v-else>—</span>
        </template>
      </el-table-column>
      <el-table-column :label="t('common.labels.createdAt')" width="160">
        <template #default="{ row }">{{ formatDateTime(row.created_at, locale) }}</template>
      </el-table-column>
      <el-table-column width="100" fixed="right">
        <template #default="{ row }">
          <el-button v-if="auth.isEngineer" size="small" link type="primary" @click.stop="openEdit(row)">{{ t('common.actions.edit') }}</el-button>
        </template>
      </el-table-column>
    </el-table>

    <el-pagination
      v-model:current-page="page"
      v-model:page-size="pageSize"
      :total="meta.total"
      layout="total, prev, pager, next"
      class="pager"
    />

    <el-dialog
      v-model="dialog.open"
      :title="dialog.editing ? t('components.editTitle') : t('components.createTitle')"
      width="560px"
    >
      <el-form label-width="140px" @submit.prevent="save">
        <el-form-item :label="t('common.labels.mpn')">
          <el-input v-model="form.mpn" :disabled="dialog.editing !== null" />
          <div class="hint">{{ t('components.mpnHint') }}</div>
        </el-form-item>
        <el-form-item :label="t('common.labels.description')">
          <el-input v-model="form.description" />
        </el-form-item>
        <el-form-item :label="t('common.labels.manufacturer')">
          <el-input v-model="form.manufacturer" />
        </el-form-item>
        <el-form-item :label="t('common.labels.uom')">
          <el-select v-model="form.uom" style="width: 120px">
            <el-option v-for="uom in UOMS" :key="uom" :value="uom" :label="uom" />
          </el-select>
        </el-form-item>
        <el-form-item :label="t('common.labels.analogs')">
          <el-input v-model="analogText" :placeholder="t('components.analogsHint')" @change="applyAnalogs" />
        </el-form-item>
      </el-form>
      <ErrorAlert :failure="formFailure" />
      <template #footer>
        <el-button @click="dialog.open = false">{{ t('common.actions.cancel') }}</el-button>
        <el-button type="primary" :loading="saving" @click="save">{{ t('common.actions.save') }}</el-button>
      </template>
    </el-dialog>

    <el-card v-if="selected" class="where-used" shadow="never">
      <template #header>{{ t('common.actions.whereUsed') }}: <span class="mono">{{ selected }}</span></template>
      <WhereUsedPanel :sku="selected" kind="component" />
    </el-card>
  </div>
</template>

<style scoped>
.pager {
  margin-top: 12px;
}
.where-used {
  margin-top: 16px;
}
.hint {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}
</style>
