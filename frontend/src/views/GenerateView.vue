<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { ElMessage } from 'element-plus'
import { api, type ItemOut, type NextNumberOut } from '@/api/client'
import { failureOf, type ApiFailure } from '@/api/errors'
import { useAuthStore } from '@/stores/auth'
import { useDictsStore } from '@/stores/dicts'
import { copyText, UOMS } from '@/utils/format'
import ErrorAlert from '@/components/ErrorAlert.vue'
import TypeTag from '@/components/TypeTag.vue'

// Generator (REQ-UI-02): project → type → group, preview of the next number (GET /items/next-number,
// no reservation), "Create" reserves it (POST /items) and copies the sku to the clipboard;
// "Create another in the same group" keeps the selection and only clears the name.
const { t } = useI18n()
const router = useRouter()
const auth = useAuthStore()
const dicts = useDictsStore()

const form = reactive({ project: '', type: '', group: '', name: '', designation: '', uom: 'шт' })
const next = ref<NextNumberOut | null>(null)
const created = ref<ItemOut | null>(null)
const failure = ref<ApiFailure | null>(null)
const previewing = ref(false)
const saving = ref(false)

const typeOptions = computed(() => dicts.typesFor(form.project || null))
const groupOptions = computed(() => dicts.groupsFor(form.project || null, form.type || null))
const complete = computed(() => Boolean(form.project && form.type && form.group))
const canCreate = computed(() => auth.isEngineer && complete.value && form.name.trim().length > 0)

async function preview(): Promise<void> {
  next.value = null
  failure.value = null
  if (!complete.value) return
  previewing.value = true
  const { data, error, response } = await api.GET('/api/v1/items/next-number', {
    params: { query: { project: form.project, type: form.type, group: form.group } },
  })
  previewing.value = false
  if (data) next.value = data
  else failure.value = failureOf(error, response)
}

watch(() => [form.project, form.type, form.group], () => {
  created.value = null
  void preview()
})

watch(
  () => form.project,
  () => {
    form.type = ''
  },
)
watch(
  () => form.type,
  () => {
    form.group = ''
  },
)

onMounted(async () => {
  await dicts.ensureLoaded()
})

async function create(): Promise<void> {
  failure.value = null
  saving.value = true
  const { data, error, response } = await api.POST('/api/v1/items', {
    body: {
      project: form.project,
      type: form.type,
      group: form.group,
      name: form.name.trim(),
      designation: form.designation.trim() || null,
      uom: form.uom,
    },
  })
  saving.value = false
  if (data) {
    created.value = data
    ElMessage.success(`${t('generate.created')} ${data.sku}`)
    const ok = await copyText(data.sku)
    if (!ok) ElMessage.warning(t('common.copyFailed'))
    form.name = ''
    form.designation = ''
    await preview()
  } else {
    failure.value = failureOf(error, response)
  }
}

function openCard(): void {
  if (created.value) void router.push({ name: 'item', params: { sku: created.value.sku } })
}
</script>

<template>
  <div class="page">
    <h1>{{ t('generate.title') }}</h1>
    <p class="muted">{{ t('generate.subtitle') }}</p>

    <el-form label-width="160px" class="generator" @submit.prevent="create">
      <el-form-item :label="t('common.labels.project')">
        <el-select v-model="form.project" style="width: 320px">
          <el-option v-for="option in dicts.projectOptions" :key="option.value" :value="option.value" :label="option.label" />
        </el-select>
      </el-form-item>
      <el-form-item :label="t('common.labels.type')">
        <el-select v-model="form.type" style="width: 320px">
          <el-option v-for="itemType in typeOptions" :key="itemType" :value="itemType">
            <TypeTag :type="itemType" />
          </el-option>
        </el-select>
      </el-form-item>
      <el-form-item :label="t('common.labels.group')">
        <el-select v-model="form.group" style="width: 320px">
          <el-option
            v-for="group in groupOptions"
            :key="group.group_code"
            :value="group.group_code"
            :label="`${group.group_code} — ${group.title}`"
          />
        </el-select>
      </el-form-item>
      <el-form-item :label="t('generate.nextNumber')">
        <span v-if="previewing" class="muted">{{ t('common.loading') }}</span>
        <el-tag v-else-if="next" size="large" type="success" class="mono">{{ next.sku }}</el-tag>
        <span v-else class="muted">—</span>
      </el-form-item>
      <el-form-item :label="t('common.labels.name')">
        <el-input v-model="form.name" style="width: 320px" @keyup.enter="create" />
      </el-form-item>
      <el-form-item :label="t('common.labels.designation')">
        <el-input v-model="form.designation" maxlength="32" style="width: 320px" placeholder="3111.10010.000" />
      </el-form-item>
      <el-form-item :label="t('common.labels.uom')">
        <el-select v-model="form.uom" style="width: 160px">
          <el-option v-for="uom in UOMS" :key="uom" :value="uom" :label="uom" />
        </el-select>
      </el-form-item>
      <el-form-item>
        <el-button type="primary" :disabled="!canCreate" :loading="saving" @click="create">
          {{ t('common.actions.create') }}
        </el-button>
      </el-form-item>
    </el-form>

    <ErrorAlert :failure="failure" />

    <el-alert v-if="created" type="success" :closable="false" class="created" show-icon>
      <template #title>
        <span class="mono">{{ created.sku }}</span> — {{ created.name }}
      </template>
      <el-button size="small" @click="copyText(created.sku)">{{ t('generate.copySku') }}</el-button>
      <el-button size="small" type="primary" @click="openCard">{{ t('common.actions.edit') }}</el-button>
    </el-alert>
  </div>
</template>

<style scoped>
.generator {
  max-width: 640px;
}
.created {
  margin-top: 16px;
}
</style>
