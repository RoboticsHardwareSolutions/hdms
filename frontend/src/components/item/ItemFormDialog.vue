<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { ElMessage } from 'element-plus'
import { api, type ItemIn, type ItemOut } from '@/api/client'
import { failureOf, type ApiFailure } from '@/api/errors'
import { useAuthStore } from '@/stores/auth'
import { useDictsStore } from '@/stores/dicts'
import { ITEM_TYPES, UOMS } from '@/utils/format'
import ErrorAlert from '@/components/ErrorAlert.vue'
import TypeTag from '@/components/TypeTag.vue'

// Create item dialog (REQ-UI-01/02): project → type → group (groups of the chosen type only),
// name, UoM; the sequence number is optional and only administrators may set it (REQ-ART-04).
const props = defineProps<{
  modelValue: boolean
  /** Pre-selected project/type/group and whether the group selector is locked (generator flow). */
  initial?: { project?: string; type?: string; group?: string; lockGroup?: boolean }
}>()
const emit = defineEmits<{ 'update:modelValue': [value: boolean]; created: [item: ItemOut] }>()

const { t } = useI18n()
const auth = useAuthStore()
const dicts = useDictsStore()
const failure = ref<ApiFailure | null>(null)
const saving = ref(false)

const form = reactive({
  project: '',
  type: '',
  group: '',
  name: '',
  uom: 'шт' as string,
  sequence_number: '',
  designation: '',
  repo_url: '',
})

const visible = computed({
  get: () => props.modelValue,
  set: (value: boolean) => emit('update:modelValue', value),
})
const groupLocked = computed(() => props.initial?.lockGroup === true)
const groupOptions = computed(() => dicts.groupsFor(form.project || null, form.type || null))
// Preview of the next free number — from GET /items/next-number, never a hardcoded …00000 (review #9).
const nextPreview = ref('')
let previewSeq = 0
watch(
  () => [form.project, form.type, form.group, form.sequence_number],
  async () => {
    const seq = ++previewSeq
    nextPreview.value = ''
    if (!form.project || !form.type || !form.group || form.sequence_number) return
    const { data } = await api.GET('/api/v1/items/next-number', {
      params: { query: { project: form.project, type: form.type, group: form.group } },
    })
    if (seq === previewSeq && data) nextPreview.value = data.sku
  },
)

watch(
  () => props.modelValue,
  async (open) => {
    if (!open) return
    failure.value = null
    form.project = props.initial?.project ?? ''
    form.type = props.initial?.type ?? ''
    form.group = props.initial?.group ?? ''
    form.name = ''
    form.uom = 'шт'
    form.sequence_number = ''
    form.designation = ''
    form.repo_url = ''
    await dicts.ensureLoaded()
  },
  { immediate: true }, // диалог может быть смонтирован уже открытым
)

function onProjectChange(): void {
  if (!groupLocked.value) form.group = ''
}

function onTypeChange(): void {
  if (!groupLocked.value) form.group = ''
}

async function submit(): Promise<void> {
  if (!form.project || !form.type || !form.group || !form.name.trim()) {
    failure.value = { status: 422, code: 'VALIDATION_ERROR', message: t('common.required'), details: [] }
    return
  }
  saving.value = true
  failure.value = null
  const body: ItemIn = {
    project: form.project,
    type: form.type,
    group: form.group,
    name: form.name.trim(),
    uom: form.uom,
    designation: form.designation.trim() || null,
    repo_url: form.repo_url.trim() || null,
  }
  const seq = form.sequence_number.trim()
  if (auth.isAdmin && seq !== '') {
    body.sequence_number = Number(seq)
  }
  const { data, error, response } = await api.POST('/api/v1/items', { body })
  saving.value = false
  if (data) {
    ElMessage.success(t('common.created'))
    emit('created', data)
    visible.value = false
  } else {
    failure.value = failureOf(error, response)
  }
}
</script>

<template>
  <el-dialog v-model="visible" :title="t('items.createTitle')" width="560px" destroy-on-close>
    <el-form label-width="180px" @submit.prevent="submit">
      <el-form-item :label="t('itemForm.project')" required>
        <el-select v-model="form.project" filterable @change="onProjectChange">
          <el-option v-for="option in dicts.projectOptions" :key="option.value" :value="option.value" :label="option.label" />
        </el-select>
      </el-form-item>
      <el-form-item :label="t('itemForm.type')" required>
        <el-select v-model="form.type" @change="onTypeChange">
          <el-option v-for="itemType in ITEM_TYPES" :key="itemType" :value="itemType">
            <TypeTag :type="itemType" />
          </el-option>
        </el-select>
      </el-form-item>
      <el-form-item :label="t('itemForm.group')" required>
        <el-select v-model="form.group" :disabled="groupLocked" :placeholder="t('common.labels.select')">
          <el-option
            v-for="group in groupOptions"
            :key="`${group.project_code}:${group.item_type}:${group.group_code}`"
            :value="group.group_code"
            :label="`${group.group_code} — ${group.title}`"
          />
        </el-select>
        <div v-if="form.project && form.type && !groupOptions.length" class="hint">{{ t('itemForm.noGroups') }}</div>
      </el-form-item>
      <el-form-item :label="t('itemForm.name')" required>
        <el-input v-model="form.name" maxlength="255" />
      </el-form-item>
      <el-form-item :label="t('itemForm.uom')">
        <el-select v-model="form.uom">
          <el-option v-for="uom in UOMS" :key="uom" :value="uom" :label="uom" />
        </el-select>
      </el-form-item>
      <el-form-item v-if="auth.isAdmin" :label="t('itemForm.sequence')">
        <el-input v-model="form.sequence_number" :placeholder="t('items.sequenceHint')" />
      </el-form-item>
      <el-form-item :label="t('itemForm.designation')">
        <el-input v-model="form.designation" maxlength="32" placeholder="3111.10010.000" />
        <div class="hint">{{ t('itemForm.designationHint') }}</div>
      </el-form-item>
      <el-form-item :label="t('itemForm.repoUrl')">
        <el-input v-model="form.repo_url" placeholder="https://github.com/org/repo" />
      </el-form-item>
      <el-form-item v-if="nextPreview" :label="t('generate.nextNumber')">
        <span class="preview">{{ nextPreview }}</span>
      </el-form-item>
    </el-form>
    <ErrorAlert :failure="failure" />
    <template #footer>
      <el-button @click="visible = false">{{ t('common.actions.cancel') }}</el-button>
      <el-button type="primary" :loading="saving" @click="submit">{{ t('common.actions.create') }}</el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.hint {
  font-size: 12px;
  color: var(--el-text-color-secondary);
  margin-top: 4px;
}
.preview {
  font-family: ui-monospace, Menlo, Consolas, monospace;
  color: var(--el-text-color-secondary);
}
</style>
