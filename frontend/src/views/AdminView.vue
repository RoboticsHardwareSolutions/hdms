<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { ElMessage } from 'element-plus'
import { api, type GroupIn, type GroupOut, type LdapRoleEntry, type ProjectIn, type ProjectOut } from '@/api/client'
import { failureOf, type ApiFailure } from '@/api/errors'
import { useDictsStore } from '@/stores/dicts'
import { SYSTEM_ROLES } from '@/utils/format'
import ErrorAlert from '@/components/ErrorAlert.vue'

// Administration (§3): projects and groups dictionaries (REQ-ART-02), LDAP group → role mapping (REQ-ROLE-03).
const { t } = useI18n()
const dicts = useDictsStore()

const failure = ref<ApiFailure | null>(null)
const currentProject = ref<string>('')
const groups = ref<GroupOut[]>([])
const groupsLoading = ref(false)

const projectDialog = reactive<{ open: boolean }>({ open: false })
const projectForm = reactive<ProjectIn>({ project_code: '', title: '' })
const projectFailure = ref<ApiFailure | null>(null)

const groupDialog = reactive<{ open: boolean }>({ open: false })
const groupForm = reactive<GroupIn>({ item_type: '', group_code: '', title: '' })
const groupFailure = ref<ApiFailure | null>(null)

const entries = ref<LdapRoleEntry[]>([])
const ldapFailure = ref<ApiFailure | null>(null)
const savingLdap = ref(false)

const groupColumns = computed(() => {
  const byType = new Map<string, GroupOut[]>()
  for (const group of groups.value) {
    const list = byType.get(group.item_type) ?? []
    list.push(group)
    byType.set(group.item_type, list)
  }
  return [...byType.entries()].sort(([a], [b]) => a.localeCompare(b))
})

async function loadProjects(): Promise<void> {
  await dicts.loadProjects()
}

async function loadGroups(): Promise<void> {
  if (!currentProject.value) {
    groups.value = []
    return
  }
  groupsLoading.value = true
  const { data, error, response } = await api.GET('/api/v1/projects/{project_code}/groups', {
    params: { path: { project_code: currentProject.value } },
  })
  groupsLoading.value = false
  if (data) groups.value = data
  else failure.value = failureOf(error, response)
}

onMounted(async () => {
  await dicts.ensureLoaded()
  currentProject.value = dicts.projects[0]?.project_code ?? ''
  await loadGroups()
  await loadLdap()
})

async function createProject(): Promise<void> {
  projectFailure.value = null
  const { data, error, response } = await api.POST('/api/v1/projects', {
    body: { project_code: projectForm.project_code.trim().toUpperCase(), title: projectForm.title.trim() },
  })
  if (data) {
    ElMessage.success(`${t('common.created')}: ${data.project_code}`)
    projectDialog.open = false
    Object.assign(projectForm, { project_code: '', title: '' })
    dicts.invalidate()
    await loadProjects()
  } else {
    projectFailure.value = failureOf(error, response)
  }
}

async function createGroup(): Promise<void> {
  groupFailure.value = null
  const { data, error, response } = await api.POST('/api/v1/projects/{project_code}/groups', {
    params: { path: { project_code: currentProject.value } },
    body: { ...groupForm, group_code: groupForm.group_code.trim().toUpperCase(), title: groupForm.title.trim() },
  })
  if (data) {
    ElMessage.success(`${t('common.created')}: ${data.item_type}/${data.group_code}`)
    groupDialog.open = false
    Object.assign(groupForm, { item_type: '', group_code: '', title: '' })
    dicts.invalidate()
    await loadGroups()
  } else {
    groupFailure.value = failureOf(error, response)
  }
}

async function loadLdap(): Promise<void> {
  const { data, error, response } = await api.GET('/api/v1/admin/ldap-roles')
  if (data) entries.value = data.entries.map((e) => ({ ...e }))
  else ldapFailure.value = failureOf(error, response)
}

function addEntry(): void {
  entries.value.push({ group_dn: '', role: 'reader' })
}

function removeEntry(index: number): void {
  entries.value.splice(index, 1)
}

async function saveLdap(): Promise<void> {
  ldapFailure.value = null
  savingLdap.value = true
  const { data, error, response } = await api.PUT('/api/v1/admin/ldap-roles', {
    body: { entries: entries.value.map((e) => ({ group_dn: e.group_dn.trim(), role: e.role })) },
  })
  savingLdap.value = false
  if (data) {
    entries.value = data.entries.map((e) => ({ ...e }))
    ElMessage.success(t('common.saved'))
  } else {
    ldapFailure.value = failureOf(error, response)
  }
}
</script>

<template>
  <div class="page">
    <h1>{{ t('admin.title') }}</h1>
    <p class="muted">{{ t('admin.subtitle') }}</p>

    <el-row :gutter="24">
      <el-col :span="10">
        <el-card shadow="never">
          <template #header>
            <div class="card-header">
              <span>{{ t('admin.projects.title') }}</span>
              <el-button size="small" type="primary" @click="projectDialog.open = true">{{ t('admin.projects.createTitle') }}</el-button>
            </div>
          </template>
          <el-table :data="dicts.projects" size="small" highlight-current-row @row-click="(row: ProjectOut) => { currentProject = row.project_code; loadGroups() }">
            <el-table-column prop="project_code" :label="t('common.labels.code')" width="80">
              <template #default="{ row }"><span class="mono">{{ row.project_code }}</span></template>
            </el-table-column>
            <el-table-column prop="title" :label="t('common.labels.title')" />
          </el-table>
        </el-card>
      </el-col>

      <el-col :span="14">
        <el-card shadow="never">
          <template #header>
            <div class="card-header">
              <span>{{ t('admin.projects.groupsFor') }}: <span class="mono">{{ currentProject || '—' }}</span></span>
              <el-button size="small" type="primary" :disabled="!currentProject" @click="groupDialog.open = true">{{ t('admin.groups.createTitle') }}</el-button>
            </div>
          </template>
          <div v-if="!groups.length" class="muted">{{ t('admin.groups.empty') }}</div>
          <el-descriptions v-for="[itemType, list] in groupColumns" :key="itemType" :column="1" size="small" border class="groups">
            <el-descriptions-item>
              <template #label><span class="mono">{{ itemType }}</span></template>
              <span v-for="group in list" :key="group.group_code" class="group-item mono">{{ group.group_code }} — {{ group.title }}</span>
            </el-descriptions-item>
          </el-descriptions>
        </el-card>
      </el-col>
    </el-row>

    <ErrorAlert :failure="failure" />

    <el-card shadow="never" class="ldap">
      <template #header>
        <div class="card-header">
          <span>{{ t('admin.ldapRoles.title') }}</span>
          <span>
            <el-button size="small" @click="addEntry">{{ t('admin.ldapRoles.add') }}</el-button>
            <el-button size="small" type="primary" :loading="savingLdap" @click="saveLdap">{{ t('common.actions.save') }}</el-button>
          </span>
        </div>
      </template>
      <p class="muted">{{ t('admin.ldapRoles.subtitle') }}</p>
      <div v-if="!entries.length" class="muted">{{ t('admin.ldapRoles.empty') }}</div>
      <el-table v-else :data="entries" size="small">
        <el-table-column :label="t('admin.ldapRoles.groupDn')" min-width="360">
          <template #default="{ row }"><el-input v-model="row.group_dn" size="small" class="mono" /></template>
        </el-table-column>
        <el-table-column :label="t('common.labels.role')" width="200">
          <template #default="{ row }">
            <el-select v-model="row.role" size="small">
              <el-option v-for="role in SYSTEM_ROLES" :key="role" :value="role" :label="t(`roles.${role}`)" />
            </el-select>
          </template>
        </el-table-column>
        <el-table-column width="80">
          <template #default="{ $index }">
            <el-button size="small" link type="danger" @click="removeEntry($index)">✕</el-button>
          </template>
        </el-table-column>
      </el-table>
      <ErrorAlert :failure="ldapFailure" />
    </el-card>

    <el-dialog v-model="projectDialog.open" :title="t('admin.projects.createTitle')" width="480px">
      <el-form label-width="140px" @submit.prevent="createProject">
        <el-form-item :label="t('common.labels.code')"><el-input v-model="projectForm.project_code" maxlength="2" /></el-form-item>
        <el-form-item :label="t('common.labels.title')"><el-input v-model="projectForm.title" /></el-form-item>
      </el-form>
      <ErrorAlert :failure="projectFailure" />
      <template #footer>
        <el-button @click="projectDialog.open = false">{{ t('common.actions.cancel') }}</el-button>
        <el-button type="primary" @click="createProject">{{ t('common.actions.create') }}</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="groupDialog.open" :title="t('admin.groups.createTitle')" width="480px">
      <el-form label-width="140px" @submit.prevent="createGroup">
        <el-form-item :label="t('common.labels.type')">
          <el-select v-model="groupForm.item_type" style="width: 100px">
            <el-option v-for="role in ['P', 'A', 'D', 'E', 'B', 'C', 'G']" :key="role" :value="role" :label="`${role} · ${t(`types.${role}`)}`" />
          </el-select>
        </el-form-item>
        <el-form-item :label="t('common.labels.code')"><el-input v-model="groupForm.group_code" maxlength="2" /></el-form-item>
        <el-form-item :label="t('common.labels.title')"><el-input v-model="groupForm.title" /></el-form-item>
      </el-form>
      <ErrorAlert :failure="groupFailure" />
      <template #footer>
        <el-button @click="groupDialog.open = false">{{ t('common.actions.cancel') }}</el-button>
        <el-button type="primary" @click="createGroup">{{ t('common.actions.create') }}</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}
.groups {
  margin-bottom: 8px;
}
.group-item {
  margin-right: 16px;
}
.ldap {
  margin-top: 16px;
}
</style>
