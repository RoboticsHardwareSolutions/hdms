<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { ElMessage, type UploadFile, type UploadUserFile } from 'element-plus'
import { api, type FileOut, type ItemOut, type RevisionOut } from '@/api/client'
import { failureOf, type ApiFailure } from '@/api/errors'
import { FILE_ROLES, formatBytes, formatDateTime } from '@/utils/format'
import ErrorAlert from '@/components/ErrorAlert.vue'

// Files of a revision (REQ-NF-02): list, download (blob, cookie credentials), upload into the draft.
const props = defineProps<{ item: ItemOut; revision: RevisionOut; canEdit: boolean }>()
const { t, locale } = useI18n()

const files = ref<FileOut[]>([])
const failure = ref<ApiFailure | null>(null)
const loading = ref(false)
const uploading = ref(false)
const uploadForm = reactive<{ file_name: string; file_role: string; raw: File | null }>({
  file_name: '',
  file_role: 'other',
  raw: null,
})
const fileList = ref<UploadUserFile[]>([])

const draft = computed(() => props.revision.status === 'In_Development')
const roleOptions = computed(() =>
  FILE_ROLES.map((role) => ({ value: role, label: t(`fileRoles.${role}`) })),
)

async function load(): Promise<void> {
  loading.value = true
  failure.value = null
  const { data, error, response } = await api.GET('/api/v1/items/{sku}/revisions/{rev}/files', {
    params: { path: { sku: props.item.sku, rev: props.revision.revision_code } },
  })
  loading.value = false
  if (data) files.value = data
  else failure.value = failureOf(error, response)
}

watch(() => [props.item.sku, props.revision.revision_code], load, { immediate: true })

function onFileChange(uploadFile: UploadFile): void {
  uploadForm.raw = uploadFile.raw ?? null
  if (!uploadForm.file_name && uploadFile.name) uploadForm.file_name = uploadFile.name
}

function onFileRemove(): void {
  uploadForm.raw = null
}

async function upload(): Promise<void> {
  if (!uploadForm.raw) {
    failure.value = { status: 422, code: 'VALIDATION_ERROR', message: t('common.labels.file'), details: [] }
    return
  }
  const form = new FormData()
  form.append('file', uploadForm.raw)
  form.append('file_role', uploadForm.file_role)
  if (uploadForm.file_name.trim()) form.append('file_name', uploadForm.file_name.trim())
  uploading.value = true
  failure.value = null
  // multipart goes through plain fetch: openapi-fetch types binary bodies as strings
  const response = await fetch(`/api/v1/items/${encodeURIComponent(props.item.sku)}/revisions/${encodeURIComponent(props.revision.revision_code)}/files`, {
    method: 'POST',
    body: form,
    credentials: 'include',
  })
  uploading.value = false
  if (response.ok) {
    ElMessage.success(t('common.saved'))
    uploadForm.file_name = ''
    uploadForm.raw = null
    fileList.value = []
    await load()
  } else {
    failure.value = failureOf((await response.json().catch(() => undefined)) as never, response)
  }
}

async function download(file: FileOut): Promise<void> {
  const response = await fetch(
    `/api/v1/items/${encodeURIComponent(props.item.sku)}/revisions/${encodeURIComponent(props.revision.revision_code)}/files/${file.file_id}`,
    { credentials: 'include' },
  )
  if (!response.ok) {
    failure.value = failureOf((await response.json().catch(() => undefined)) as never, response)
    return
  }
  const blob = await response.blob()
  const url = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = file.file_name.split('/').pop() ?? file.file_name
  document.body.appendChild(anchor)
  anchor.click()
  anchor.remove()
  URL.revokeObjectURL(url)
}

defineExpose({ load })
</script>

<template>
  <div>
    <ErrorAlert :failure="failure" />
    <el-table v-loading="loading" :data="files" size="small" border :empty-text="t('item.files.empty')">
      <el-table-column :label="t('common.labels.fileName')" min-width="240" prop="file_name" />
      <el-table-column :label="t('common.labels.fileRole')" width="130">
        <template #default="{ row }">
          {{ t(`fileRoles.${(row as FileOut).file_role}`) }}
        </template>
      </el-table-column>
      <el-table-column :label="t('common.labels.size')" width="100">
        <template #default="{ row }">{{ formatBytes((row as FileOut).size_bytes) }}</template>
      </el-table-column>
      <el-table-column :label="t('common.labels.sha256')" width="120">
        <template #default="{ row }">
          <span class="mono" :title="(row as FileOut).sha256">{{ (row as FileOut).sha256.slice(0, 12) }}…</span>
        </template>
      </el-table-column>
      <el-table-column :label="t('common.labels.createdAt')" width="150">
        <template #default="{ row }">{{ formatDateTime((row as FileOut).uploaded_at, locale) }}</template>
      </el-table-column>
      <el-table-column width="110">
        <template #default="{ row }">
          <el-button link type="primary" size="small" @click="download(row as FileOut)">{{ t('common.actions.download') }}</el-button>
        </template>
      </el-table-column>
    </el-table>

    <el-form v-if="canEdit && draft" inline class="upload">
      <el-form-item :label="t('common.labels.file')">
        <el-upload
          v-model:file-list="fileList"
          :auto-upload="false"
          :limit="1"
          :on-change="onFileChange"
          :on-remove="onFileRemove"
        >
          <el-button>{{ t('common.actions.upload') }}</el-button>
        </el-upload>
      </el-form-item>
      <el-form-item :label="t('common.labels.fileName')">
        <el-input v-model="uploadForm.file_name" placeholder="doc/pcb/x.pdf" />
      </el-form-item>
      <el-form-item :label="t('common.labels.fileRole')">
        <el-select v-model="uploadForm.file_role" style="width: 160px">
          <el-option v-for="option in roleOptions" :key="option.value" :value="option.value" :label="option.label" />
        </el-select>
      </el-form-item>
      <el-form-item>
        <el-button type="primary" :loading="uploading" :disabled="!uploadForm.raw" @click="upload">
          {{ t('common.actions.upload') }}
        </el-button>
      </el-form-item>
      <div class="hint">{{ t('item.files.roleHint') }}</div>
    </el-form>
    <p v-else-if="canEdit" class="muted">{{ t('item.files.draftOnly') }}</p>
  </div>
</template>

<style scoped>
.mono {
  font-family: ui-monospace, Menlo, Consolas, monospace;
}
.upload {
  margin-top: 12px;
}
.hint {
  font-size: 12px;
  color: var(--el-text-color-secondary);
  width: 100%;
}
</style>
