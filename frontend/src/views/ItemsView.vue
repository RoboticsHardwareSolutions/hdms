<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { ElMessage } from 'element-plus'
import { api, type ItemOut, type PageMeta } from '@/api/client'
import { failureOf, type ApiFailure } from '@/api/errors'
import { useAuthStore } from '@/stores/auth'
import { useDictsStore } from '@/stores/dicts'
import { ITEM_TYPES, formatDateTime } from '@/utils/format'
import ErrorAlert from '@/components/ErrorAlert.vue'
import ItemFormDialog from '@/components/item/ItemFormDialog.vue'
import TypeTag from '@/components/TypeTag.vue'

// Registry (REQ-UI-01): search + filters, paginated table, create dialog; row → item card.
const { t, locale } = useI18n()
const router = useRouter()
const auth = useAuthStore()
const dicts = useDictsStore()

const items = ref<ItemOut[]>([])
const meta = ref<PageMeta>({ total: 0, limit: 50, offset: 0 })
const failure = ref<ApiFailure | null>(null)
const loading = ref(false)
const createOpen = ref(false)

const filters = reactive({ q: '', type: '', project: '', group: '', include_deleted: false })
const page = ref(1)
const pageSize = ref(50)

const groupOptions = computed(() => dicts.groupsFor(filters.project || null, filters.type || null))
const totalPages = computed(() => Math.max(1, Math.ceil(meta.value.total / pageSize.value)))

async function load(): Promise<void> {
  loading.value = true
  failure.value = null
  const { data, error, response } = await api.GET('/api/v1/items', {
    params: {
      query: {
        q: filters.q.trim() || undefined,
        type: filters.type || undefined,
        project: filters.project || undefined,
        group: filters.group || undefined,
        include_deleted: filters.include_deleted,
        limit: pageSize.value,
        offset: (page.value - 1) * pageSize.value,
      },
    },
  })
  loading.value = false
  if (data) {
    items.value = data.items
    meta.value = data.meta
  } else {
    failure.value = failureOf(error, response)
  }
}

function search(): void {
  page.value = 1
  void load()
}

watch([page, pageSize], () => {
  if (page.value > totalPages.value) page.value = totalPages.value
  void load()
})

watch(
  () => [filters.project, filters.type],
  () => {
    filters.group = ''
  },
)

onMounted(async () => {
  await dicts.ensureLoaded()
  await load()
})

function openItem(row: ItemOut): void {
  void router.push({ name: 'item', params: { sku: row.sku } })
}

function onCreated(item: ItemOut): void {
  ElMessage.success(`${t('common.created')}: ${item.sku}`)
  void load()
}
</script>

<template>
  <div class="page">
    <h1>{{ t('items.title') }}</h1>
    <p class="muted">{{ t('items.subtitle') }}</p>

    <el-form inline class="filters" @submit.prevent="search">
      <el-form-item :label="t('common.labels.search')">
        <el-input v-model="filters.q" clearable :placeholder="t('common.labels.sku') + ' / ' + t('common.labels.designation') + ' / ' + t('common.labels.name')" @keyup.enter="search" @clear="search" />
      </el-form-item>
      <el-form-item :label="t('common.labels.type')">
        <el-select v-model="filters.type" clearable style="width: 150px" @change="search">
          <el-option v-for="itemType in ITEM_TYPES" :key="itemType" :value="itemType" :label="`${itemType} · ${t(`types.${itemType}`)}`" />
        </el-select>
      </el-form-item>
      <el-form-item :label="t('common.labels.project')">
        <el-select v-model="filters.project" clearable style="width: 200px" @change="search">
          <el-option v-for="option in dicts.projectOptions" :key="option.value" :value="option.value" :label="option.label" />
        </el-select>
      </el-form-item>
      <el-form-item :label="t('common.labels.group')">
        <el-select v-model="filters.group" clearable style="width: 200px" @change="search">
          <el-option v-for="group in groupOptions" :key="group.group_code" :value="group.group_code" :label="`${group.group_code} — ${group.title}`" />
        </el-select>
      </el-form-item>
      <el-form-item>
        <el-checkbox v-model="filters.include_deleted" @change="search">{{ t('common.labels.includeDeleted') }}</el-checkbox>
      </el-form-item>
      <el-form-item>
        <el-button type="primary" @click="search">{{ t('common.actions.search') }}</el-button>
      </el-form-item>
      <el-form-item>
        <el-button v-if="auth.isEngineer" type="success" @click="createOpen = true">{{ t('common.actions.create') }}</el-button>
      </el-form-item>
    </el-form>

    <ErrorAlert :failure="failure" />

    <el-table v-loading="loading" :data="items" size="small" border stripe :empty-text="t('common.empty')" class="clickable" @row-click="openItem">
      <el-table-column :label="t('common.labels.sku')" min-width="150">
        <template #default="{ row }">
          <span class="mono">{{ (row as ItemOut).sku }}</span>
          <el-tag v-if="(row as ItemOut).deleted_at" size="small" type="info">{{ t('items.rowDeleted') }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column :label="t('common.labels.name')" min-width="240" prop="name" />
      <el-table-column :label="t('common.labels.designation')" width="150">
        <template #default="{ row }">
          <span v-if="(row as ItemOut).designation" class="mono">{{ (row as ItemOut).designation }}</span>
        </template>
      </el-table-column>
      <el-table-column :label="t('common.labels.type')" width="170">
        <template #default="{ row }">
          <TypeTag :type="(row as ItemOut).type" />
        </template>
      </el-table-column>
      <el-table-column :label="t('common.labels.project') + ' / ' + t('common.labels.group')" width="140">
        <template #default="{ row }">{{ (row as ItemOut).project }} / {{ (row as ItemOut).group }}</template>
      </el-table-column>
      <el-table-column :label="t('common.labels.uom')" width="90" prop="uom" />
      <el-table-column :label="t('common.labels.createdAt')" width="150">
        <template #default="{ row }">{{ formatDateTime((row as ItemOut).created_at, locale) }}</template>
      </el-table-column>
    </el-table>

    <el-pagination
      v-model:current-page="page"
      v-model:page-size="pageSize"
      :total="meta.total"
      :page-sizes="[20, 50, 100]"
      layout="total, sizes, prev, pager, next"
      class="pager"
    />

    <ItemFormDialog v-model="createOpen" @created="onCreated" />
  </div>
</template>

<style scoped>
.filters {
  margin-bottom: 4px;
}
.clickable :deep(.el-table__row) {
  cursor: pointer;
}
.mono {
  font-family: ui-monospace, Menlo, Consolas, monospace;
}
.pager {
  margin-top: 12px;
}
</style>
