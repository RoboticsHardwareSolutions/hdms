<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { ElMessage } from 'element-plus'
import { api, type TokenOut } from '@/api/client'
import { failureOf, type ApiFailure } from '@/api/errors'
import { copyText, formatDateTime } from '@/utils/format'
import ErrorAlert from '@/components/ErrorAlert.vue'

// Personal API tokens (REQ-ROLE-02): shown once on issue, stored as a hash, revocable.
const { t, locale } = useI18n()

const tokens = ref<TokenOut[]>([])
const issued = ref<TokenOut | null>(null)
const failure = ref<ApiFailure | null>(null)
const loading = ref(false)
const label = ref('')

async function load(): Promise<void> {
  loading.value = true
  const { data, error, response } = await api.GET('/api/v1/auth/tokens')
  loading.value = false
  if (data) tokens.value = data
  else failure.value = failureOf(error, response)
}

onMounted(load)

async function issue(): Promise<void> {
  failure.value = null
  const body = { label: label.value.trim() || null }
  const { data, error, response } = await api.POST('/api/v1/auth/tokens', { body })
  if (data) {
    issued.value = data
    label.value = ''
    ElMessage.success(t('common.created'))
    await load()
  } else {
    failure.value = failureOf(error, response)
  }
}

async function revoke(token: TokenOut): Promise<void> {
  failure.value = null
  const { error, response } = await api.DELETE('/api/v1/auth/tokens/{token_id}', {
    params: { path: { token_id: token.token_id } },
  })
  if (response.ok) {
    ElMessage.success(t('common.deleted'))
    await load()
  } else {
    failure.value = failureOf(error, response)
  }
}

async function copy(value: string): Promise<void> {
  const ok = await copyText(value)
  ElMessage({ message: ok ? t('common.copied') : t('common.copyFailed'), type: ok ? 'success' : 'warning' })
}

function hideIssued(): void {
  issued.value = null
}
</script>

<template>
  <div class="page">
    <h1>{{ t('tokens.title') }}</h1>
    <p class="muted">{{ t('tokens.subtitle') }}</p>

    <el-alert v-if="issued?.token" type="success" show-icon :closable="true" @close="hideIssued" class="issued">
      <template #title>{{ t('tokens.issued') }}</template>
      <code class="token">{{ issued.token }}</code>
      <el-button size="small" type="primary" plain @click="copy(issued.token)">{{ t('common.actions.copy') }}</el-button>
    </el-alert>

    <ErrorAlert :failure="failure" />

    <el-form inline class="issue">
      <el-form-item :label="t('common.labels.label')">
        <el-input v-model="label" :placeholder="t('tokens.issueTitle')" maxlength="100" />
      </el-form-item>
      <el-form-item>
        <el-button type="primary" @click="issue">{{ t('common.actions.issue') }}</el-button>
      </el-form-item>
    </el-form>

    <el-table v-loading="loading" :data="tokens" size="small" border :empty-text="t('tokens.empty')">
      <el-table-column :label="t('common.labels.tokenId')" width="160" prop="token_id" />
      <el-table-column :label="t('common.labels.label')" min-width="160">
        <template #default="{ row }">{{ (row as TokenOut).label ?? '—' }}</template>
      </el-table-column>
      <el-table-column :label="t('common.labels.createdAt')" width="150">
        <template #default="{ row }">{{ formatDateTime((row as TokenOut).created_at, locale) }}</template>
      </el-table-column>
      <el-table-column :label="t('common.labels.lastUsed')" width="150">
        <template #default="{ row }">{{ formatDateTime((row as TokenOut).last_used_at, locale) }}</template>
      </el-table-column>
      <el-table-column width="110">
        <template #default="{ row }">
          <el-popconfirm :title="t('common.confirmRevoke')" confirm-button-type="danger" @confirm="revoke(row as TokenOut)">
            <template #reference>
              <el-button link type="danger" size="small">{{ t('common.actions.revoke') }}</el-button>
            </template>
          </el-popconfirm>
        </template>
      </el-table-column>
    </el-table>
  </div>
</template>

<style scoped>
.issued {
  margin-bottom: 12px;
}
.token {
  font-family: ui-monospace, Menlo, Consolas, monospace;
  word-break: break-all;
  margin-right: 8px;
}
.issue {
  margin-bottom: 8px;
}
</style>
