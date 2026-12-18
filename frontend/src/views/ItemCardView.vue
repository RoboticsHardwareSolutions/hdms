<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { ElMessage } from 'element-plus'
import {
  api,
  type ItemOut,
  type ItemPatch,
  type RevisionDetailOut,
  type RevisionOut,
} from '@/api/client'
import { failureOf, type ApiFailure } from '@/api/errors'
import { useAuthStore } from '@/stores/auth'
import { formatDateTime, UOMS } from '@/utils/format'
import ErrorAlert from '@/components/ErrorAlert.vue'
import StatusTag from '@/components/StatusTag.vue'
import TypeTag from '@/components/TypeTag.vue'
import LinesTable from '@/components/item/LinesTable.vue'
import LinesEditDialog from '@/components/item/LinesEditDialog.vue'
import FilesPanel from '@/components/item/FilesPanel.vue'
import WhereUsedPanel from '@/components/item/WhereUsedPanel.vue'
import AuditTable from '@/components/item/AuditTable.vue'

// Item card (REQ-UI-01): header + tabs — revisions (create/approve/delete), structure (manual
// lines), files (upload/download), where-used, audit log.
const props = defineProps<{ sku: string }>()
const { t, locale } = useI18n()
const route = useRoute()
const router = useRouter()
const auth = useAuthStore()

const item = ref<ItemOut | null>(null)
const revisions = ref<RevisionOut[]>([])
const selectedCode = ref('')
const detail = ref<RevisionDetailOut | null>(null)
const failure = ref<ApiFailure | null>(null)
const dialogFailure = ref<ApiFailure | null>(null)
const loading = ref(false)

const tab = ref<'revisions' | 'lines' | 'files' | 'whereUsed' | 'audit'>('revisions')

const selected = computed(() => revisions.value.find((r) => r.revision_code === selectedCode.value) ?? null)
const canEdit = computed(() => auth.isEngineer && selected.value?.status === 'In_Development')
const hasRevisions = computed(() => revisions.value.length > 0)

const editOpen = ref(false)
const editForm = reactive({ name: '', designation: '', repo_url: '', uom: 'шт' })

const newOpen = ref(false)
const newForm = reactive({ change_note: '', notice_number: '' })

const approveOpen = ref(false)
const approveForm = reactive({ comment: '', notice_number: '' })

const linesOpen = ref(false)

async function loadItem(): Promise<void> {
  loading.value = true
  failure.value = null
  let result = await api.GET('/api/v1/items/{sku}', { params: { path: { sku: props.sku } } })
  if (result.response.status === 404) {
    result = await api.GET('/api/v1/items/{sku}', {
      params: { path: { sku: props.sku }, query: { include_deleted: true } },
    })
  }
  loading.value = false
  if (result.data) item.value = result.data
  else failure.value = failureOf(result.error, result.response)
}

async function loadRevisions(): Promise<void> {
  const { data, error, response } = await api.GET('/api/v1/items/{sku}/revisions', {
    params: { path: { sku: props.sku } },
  })
  if (data) {
    revisions.value = data
    const wanted = selectedCode.value || (typeof route.query.rev === 'string' ? route.query.rev : '')
    const codes = data.map((r) => r.revision_code)
    if (wanted && codes.includes(wanted)) selectedCode.value = wanted
    else selectedCode.value = (data.find((r) => r.status === 'In_Development') ?? data[0])?.revision_code ?? ''
  } else {
    failure.value = failureOf(error, response)
  }
}

async function loadDetail(): Promise<void> {
  if (!selectedCode.value) {
    detail.value = null
    return
  }
  const { data, error, response } = await api.GET('/api/v1/items/{sku}/revisions/{rev}', {
    params: { path: { sku: props.sku, rev: selectedCode.value } },
  })
  if (data) detail.value = data
  else failure.value = failureOf(error, response)
}

async function loadAll(): Promise<void> {
  await Promise.all([loadItem(), loadRevisions()])
  await loadDetail()
}

onMounted(loadAll)
watch(() => props.sku, loadAll)
watch(selectedCode, loadDetail)

function back(): void {
  void router.push({ name: 'items' })
}

function openEdit(): void {
  if (!item.value) return
  editForm.name = item.value.name
  editForm.designation = item.value.designation ?? ''
  editForm.repo_url = item.value.repo_url ?? ''
  editForm.uom = item.value.uom
  dialogFailure.value = null
  editOpen.value = true
}

async function saveEdit(): Promise<void> {
  const body: ItemPatch = {
    name: editForm.name.trim(),
    designation: editForm.designation.trim() || null,
    repo_url: editForm.repo_url.trim() || null,
  }
  if (!hasRevisions.value) body.uom = editForm.uom
  const { error, response } = await api.PATCH('/api/v1/items/{sku}', { params: { path: { sku: props.sku } }, body })
  if (response.ok) {
    ElMessage.success(t('common.saved'))
    editOpen.value = false
    await loadItem()
  } else {
    dialogFailure.value = failureOf(error, response)
  }
}

async function deleteItem(): Promise<void> {
  const { error, response } = await api.DELETE('/api/v1/items/{sku}', { params: { path: { sku: props.sku } } })
  if (response.ok) {
    ElMessage.success(t('common.deleted'))
    void router.push({ name: 'items' })
  } else {
    failure.value = failureOf(error, response)
  }
}

function openNew(): void {
  newForm.change_note = ''
  newForm.notice_number = ''
  dialogFailure.value = null
  newOpen.value = true
}

async function saveNew(): Promise<void> {
  const { data, error, response } = await api.POST('/api/v1/items/{sku}/revisions', {
    params: { path: { sku: props.sku } },
    body: { change_note: newForm.change_note.trim() || null, notice_number: newForm.notice_number.trim() || null },
  })
  if (data) {
    ElMessage.success(t('common.created'))
    newOpen.value = false
    selectedCode.value = data.revision_code
    await loadRevisions()
  } else {
    dialogFailure.value = failureOf(error, response)
  }
}

function openApprove(): void {
  approveForm.comment = ''
  approveForm.notice_number = ''
  dialogFailure.value = null
  approveOpen.value = true
}

async function saveApprove(): Promise<void> {
  if (!selected.value) return
  const { error, response } = await api.POST('/api/v1/items/{sku}/revisions/{rev}/approve', {
    params: { path: { sku: props.sku, rev: selected.value.revision_code } },
    body: { comment: approveForm.comment.trim() || null, notice_number: approveForm.notice_number.trim() || null },
  })
  if (response.ok) {
    ElMessage.success(t('statuses.Approved'))
    approveOpen.value = false
    await Promise.all([loadRevisions(), loadDetail()])
  } else {
    dialogFailure.value = failureOf(error, response)
  }
}

async function deleteDraft(): Promise<void> {
  if (!selected.value) return
  const { error, response } = await api.DELETE('/api/v1/items/{sku}/revisions/{rev}', {
    params: { path: { sku: props.sku, rev: selected.value.revision_code } },
  })
  if (response.ok) {
    ElMessage.success(t('common.deleted'))
    selectedCode.value = ''
    await loadRevisions()
  } else {
    failure.value = failureOf(error, response)
  }
}

function onLinesSaved(lines: typeof detail.value extends { lines: infer L } | null ? L : never): void {
  if (detail.value) detail.value = { ...detail.value, lines }
  void loadRevisions()
}
</script>

<template>
  <div class="page" v-loading="loading">
    <el-button link @click="back">← {{ t('item.backTitle') }}</el-button>

    <ErrorAlert :failure="failure" />

    <template v-if="item">
      <div class="head">
        <div>
          <h1 class="mono">{{ item.sku }} <el-tag v-if="item.deleted_at" type="info" size="small">{{ t('items.rowDeleted') }}</el-tag></h1>
          <div class="subtitle">{{ item.name }}</div>
        </div>
        <div class="actions">
          <el-button v-if="auth.isEngineer" @click="openEdit">{{ t('common.actions.edit') }}</el-button>
          <el-popconfirm v-if="auth.isEngineer" :title="t('common.confirmDelete')" confirm-button-type="danger" width="260" @confirm="deleteItem">
            <template #reference>
              <el-button type="danger" plain :disabled="!!item.deleted_at">{{ t('common.actions.delete') }}</el-button>
            </template>
          </el-popconfirm>
        </div>
      </div>

      <el-descriptions :column="4" border size="small" class="head-descriptions">
        <el-descriptions-item :label="t('common.labels.type')"><TypeTag :type="item.type" /></el-descriptions-item>
        <el-descriptions-item :label="t('common.labels.project')">{{ item.project }}</el-descriptions-item>
        <el-descriptions-item :label="t('common.labels.group')">{{ item.group }}</el-descriptions-item>
        <el-descriptions-item :label="t('common.labels.uom')">{{ item.uom }}</el-descriptions-item>
        <el-descriptions-item :label="t('common.labels.sequence')">{{ String(item.sequence_number).padStart(5, '0') }}</el-descriptions-item>
        <el-descriptions-item :label="t('common.labels.designation')">
          <span v-if="item.designation" class="mono">{{ item.designation }}</span>
          <span v-else>—</span>
        </el-descriptions-item>
        <el-descriptions-item :label="t('common.labels.createdAt')">{{ formatDateTime(item.created_at, locale) }}</el-descriptions-item>
        <el-descriptions-item :label="t('common.labels.repoUrl')">
          <a v-if="item.repo_url" :href="item.repo_url" target="_blank" rel="noopener">{{ item.repo_url }}</a>
          <span v-else>—</span>
        </el-descriptions-item>
        <el-descriptions-item :label="t('common.labels.deletedAt')">{{ item.deleted_at ? formatDateTime(item.deleted_at, locale) : '—' }}</el-descriptions-item>
      </el-descriptions>
      <p v-if="item.deleted_at" class="muted">{{ t('item.deleteHint') }}</p>

      <el-tabs v-model="tab" class="tabs">
        <el-tab-pane :label="t('item.tabs.revisions')" name="revisions">
          <div class="tab-actions">
            <el-button v-if="auth.isEngineer" type="primary" size="small" @click="openNew">{{ t('common.actions.newRevision') }}</el-button>
            <el-button v-if="auth.isApprover && selected?.status === 'In_Development'" type="success" size="small" @click="openApprove">{{ t('common.actions.approve') }}</el-button>
            <el-popconfirm
              v-if="auth.isEngineer && selected?.status === 'In_Development'"
              :title="t('common.confirmDeleteDraft')"
              confirm-button-type="danger"
              width="300"
              @confirm="deleteDraft"
            >
              <template #reference>
                <el-button type="danger" size="small" plain>{{ t('common.actions.deleteDraft') }}</el-button>
              </template>
            </el-popconfirm>
          </div>
          <el-table :data="revisions" size="small" border :empty-text="t('item.revisions.empty')" highlight-current-row @current-change="(row: RevisionOut | null) => row && (selectedCode = row.revision_code)">
            <el-table-column :label="t('common.labels.revision')" width="110">
              <template #default="{ row }">
                <el-radio v-model="selectedCode" :value="(row as RevisionOut).revision_code" class="rev-radio"><b>{{ (row as RevisionOut).revision_code }}</b></el-radio>
              </template>
            </el-table-column>
            <el-table-column :label="t('common.labels.status')" width="150">
              <template #default="{ row }"><StatusTag :status="(row as RevisionOut).status" /></template>
            </el-table-column>
            <el-table-column :label="t('common.labels.changeNote')" min-width="220" prop="change_note" />
            <el-table-column :label="t('common.labels.noticeNumber')" width="120" prop="notice_number" />
            <el-table-column :label="t('common.labels.createdAt')" width="150">
              <template #default="{ row }">{{ formatDateTime((row as RevisionOut).created_at, locale) }}</template>
            </el-table-column>
            <el-table-column :label="t('common.labels.approvedAt')" width="150">
              <template #default="{ row }">{{ formatDateTime((row as RevisionOut).approved_at, locale) }}</template>
            </el-table-column>
          </el-table>
        </el-tab-pane>

        <el-tab-pane :label="t('item.tabs.lines')" name="lines">
          <div class="tab-actions">
            <el-select v-model="selectedCode" size="small" style="width: 140px">
              <el-option v-for="revision in revisions" :key="revision.revision_code" :value="revision.revision_code" :label="revision.revision_code" />
            </el-select>
            <el-button v-if="canEdit" type="primary" size="small" @click="linesOpen = true">{{ t('common.actions.edit') }}</el-button>
          </div>
          <LinesTable v-if="detail" :lines="detail.lines" />
        </el-tab-pane>

        <el-tab-pane :label="t('item.tabs.files')" name="files">
          <div class="tab-actions">
            <el-select v-model="selectedCode" size="small" style="width: 140px">
              <el-option v-for="revision in revisions" :key="revision.revision_code" :value="revision.revision_code" :label="revision.revision_code" />
            </el-select>
          </div>
          <FilesPanel v-if="selected" :item="item" :revision="selected" :can-edit="auth.isEngineer" />
        </el-tab-pane>

        <el-tab-pane :label="t('item.tabs.whereUsed')" name="whereUsed">
          <WhereUsedPanel :sku="item.sku" />
        </el-tab-pane>

        <el-tab-pane :label="t('item.tabs.audit')" name="audit">
          <AuditTable :sku="item.sku" />
        </el-tab-pane>
      </el-tabs>
    </template>

    <el-dialog v-model="editOpen" :title="t('item.editTitle')" width="520px">
      <el-form label-width="160px" @submit.prevent="saveEdit">
        <el-form-item :label="t('common.labels.name')" required>
          <el-input v-model="editForm.name" maxlength="255" />
        </el-form-item>
        <el-form-item :label="t('common.labels.uom')">
          <el-select v-model="editForm.uom" :disabled="hasRevisions">
            <el-option v-for="uom in UOMS" :key="uom" :value="uom" :label="uom" />
          </el-select>
          <div v-if="hasRevisions" class="hint">{{ t('item.uomLocked') }}</div>
        </el-form-item>
        <el-form-item :label="t('common.labels.designation')">
          <el-input v-model="editForm.designation" maxlength="32" placeholder="3111.10010.000" />
        </el-form-item>
        <el-form-item :label="t('common.labels.repoUrl')">
          <el-input v-model="editForm.repo_url" />
        </el-form-item>
      </el-form>
      <ErrorAlert :failure="dialogFailure" />
      <template #footer>
        <el-button @click="editOpen = false">{{ t('common.actions.cancel') }}</el-button>
        <el-button type="primary" @click="saveEdit">{{ t('common.actions.save') }}</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="newOpen" :title="t('item.revisions.newTitle')" width="560px">
      <p class="muted">{{ t('item.revisions.newHint') }}</p>
      <el-form label-width="160px" @submit.prevent="saveNew">
        <el-form-item :label="t('common.labels.changeNote')">
          <el-input v-model="newForm.change_note" type="textarea" :rows="3" />
        </el-form-item>
        <el-form-item :label="t('common.labels.noticeNumber')">
          <el-input v-model="newForm.notice_number" maxlength="20" />
        </el-form-item>
      </el-form>
      <ErrorAlert :failure="dialogFailure" />
      <template #footer>
        <el-button @click="newOpen = false">{{ t('common.actions.cancel') }}</el-button>
        <el-button type="primary" @click="saveNew">{{ t('common.actions.create') }}</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="approveOpen" :title="t('item.revisions.approveTitle')" width="560px">
      <p class="muted">{{ t('item.revisions.approveHint') }}</p>
      <el-form label-width="160px" @submit.prevent="saveApprove">
        <el-form-item :label="t('common.labels.comment')">
          <el-input v-model="approveForm.comment" type="textarea" :rows="3" />
        </el-form-item>
        <el-form-item :label="t('common.labels.noticeNumber')">
          <el-input v-model="approveForm.notice_number" maxlength="20" />
        </el-form-item>
      </el-form>
      <ErrorAlert :failure="dialogFailure" />
      <template #footer>
        <el-button @click="approveOpen = false">{{ t('common.actions.cancel') }}</el-button>
        <el-button type="success" @click="saveApprove">{{ t('common.actions.approve') }}</el-button>
      </template>
    </el-dialog>

    <LinesEditDialog
      v-if="item && selected && detail"
      v-model="linesOpen"
      :item="item"
      :revision="selected"
      :lines="detail.lines"
      @saved="onLinesSaved"
    />
  </div>
</template>

<style scoped>
.head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 16px;
}
.head h1 {
  margin: 0;
}
.subtitle {
  color: var(--el-text-color-secondary);
  margin-bottom: 8px;
}
.head-descriptions {
  margin-bottom: 12px;
}
.tabs {
  margin-top: 8px;
}
.tab-actions {
  display: flex;
  gap: 8px;
  align-items: center;
  margin-bottom: 8px;
}
.mono {
  font-family: ui-monospace, Menlo, Consolas, monospace;
}
.hint {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}
.rev-radio {
  margin-right: 0;
}
</style>
